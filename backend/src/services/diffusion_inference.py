"""src/services/diffusion_inference.py

Purpose: DiffusionInference — runs the SDXL+ControlNet pipeline over one
         panel's ConditioningBundle to produce a colorized image, per PRD
         F-2.8:
           - Deterministic seed: ``manual_seed(md5(anime:ch:page:panel))``
             via ``src/utils/hashing.py::derive_seed`` — re-running the
             same panel always produces the same output (CLAUDE.md
             invariant #5).
           - OOM retry: on ``torch.cuda.OutOfMemoryError`` during
             generation, empties the CUDA cache and retries once at
             ``settings.inference_oom_retry_steps`` (15) instead of the
             configured default step count, re-seeding identically so the
             retry is still deterministic for the same inputs.

         This is the concrete implementation for the INFERENCE seam
         InferencePipeline (P4.3) was built with — a
         ``DiffusionInference`` instance's :meth:`colorize_panel` matches
         the pipeline's ``DiffusionFn`` signature.
PRD: F-2.8
Phase: P4.8
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog
import torch
from numpy.typing import NDArray
from PIL import Image

from src.config.settings import get_settings
from src.services.conditioning import ConditioningBundle
from src.services.model_loader import ModelLoader
from src.utils.exceptions import GPUError
from src.utils.hashing import derive_seed

logger = structlog.get_logger()


@dataclass(frozen=True)
class DiffusionResult:
    """Outcome of colorizing one panel.

    Attributes:
        image:        Colorized panel, uint8 RGB ndarray.
        seed:         The deterministic seed used (same inputs -> same seed).
        steps_used:   Actual inference step count (may be the reduced
                      OOM-retry value).
        oom_retried:  True if the first attempt OOM'd and this result came
                      from the reduced-step retry.
        device:       ``"cuda"`` or ``"cpu"``.
    """

    image: NDArray[Any]
    seed: int
    steps_used: int
    oom_retried: bool
    device: str


class DiffusionInference:
    """Runs deterministic, OOM-resilient SDXL+ControlNet inference on one panel.

    Args:
        model_loader:        Supplies the loaded pipeline. Defaults to a
                              fresh :class:`~src.services.model_loader.ModelLoader`.
        num_inference_steps: First-attempt diffusion step count. Defaults
                              to ``settings.inference_default_steps``.
        guidance_scale:       Classifier-free guidance scale. Defaults to
                              ``settings.inference_guidance_scale``.
        oom_retry_steps:      Reduced step count used on OOM retry.
                              Defaults to ``settings.inference_oom_retry_steps``.

    Example::

        inference = DiffusionInference()
        result = inference.colorize_panel("bluelock", "5", "1", 0, bundle)
    """

    def __init__(
        self,
        model_loader: ModelLoader | None = None,
        num_inference_steps: int | None = None,
        guidance_scale: float | None = None,
        oom_retry_steps: int | None = None,
    ) -> None:
        settings = get_settings()
        self._model_loader = model_loader or ModelLoader()
        self._num_inference_steps = (
            num_inference_steps
            if num_inference_steps is not None
            else settings.inference_default_steps
        )
        self._guidance_scale = (
            guidance_scale if guidance_scale is not None else settings.inference_guidance_scale
        )
        self._oom_retry_steps = (
            oom_retry_steps if oom_retry_steps is not None else settings.inference_oom_retry_steps
        )
        self._log = logger.bind(service="DiffusionInference")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def colorize_panel(
        self,
        anime_id: str,
        chapter: str,
        page: str,
        panel_index: int,
        bundle: ConditioningBundle,
    ) -> DiffusionResult:
        """Colorize one panel via SDXL+ControlNet, deterministically.

        Args:
            anime_id:    Identifier of the anime series.
            chapter:     Chapter identifier.
            page:        Page identifier.
            panel_index: Panel index within the page.
            bundle:      The panel's :class:`ConditioningBundle` from
                         :class:`~src.services.conditioning.ConditioningMerger`.

        Returns:
            A :class:`DiffusionResult`.

        Raises:
            GPUError: If generation OOMs even at the reduced retry step count.
        """
        seed = derive_seed(anime_id, chapter, page, panel_index)
        pipeline = self._model_loader.load_diffusion_pipeline()
        device = self._model_loader.pipeline_device or "cpu"

        log = self._log.bind(
            anime_id=anime_id, chapter=chapter, page=page, panel_index=panel_index, seed=seed
        )

        try:
            image = self._generate(pipeline, bundle, device, seed, self._num_inference_steps)
            log.debug("panel_colorized", steps=self._num_inference_steps, oom_retried=False)
            return DiffusionResult(
                image=image,
                seed=seed,
                steps_used=self._num_inference_steps,
                oom_retried=False,
                device=device,
            )
        except torch.cuda.OutOfMemoryError:
            log.warning(
                "diffusion_oom_retry",
                original_steps=self._num_inference_steps,
                retry_steps=self._oom_retry_steps,
            )
            torch.cuda.empty_cache()
            try:
                image = self._generate(pipeline, bundle, device, seed, self._oom_retry_steps)
                log.info("panel_colorized", steps=self._oom_retry_steps, oom_retried=True)
                return DiffusionResult(
                    image=image,
                    seed=seed,
                    steps_used=self._oom_retry_steps,
                    oom_retried=True,
                    device=device,
                )
            except torch.cuda.OutOfMemoryError as exc2:
                raise GPUError(
                    f"Diffusion OOM'd even at the reduced step count ({self._oom_retry_steps})",
                    detail={
                        "anime_id": anime_id,
                        "chapter": chapter,
                        "page": page,
                        "panel_index": panel_index,
                    },
                ) from exc2

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _generate(
        self,
        pipeline: Any,
        bundle: ConditioningBundle,
        device: str,
        seed: int,
        num_inference_steps: int,
    ) -> NDArray[Any]:
        """Invoke the diffusion pipeline once and return a uint8 RGB array.

        Args:
            pipeline:            The loaded SDXL+ControlNet pipeline (or a
                                  test fake exposing the same
                                  ``__call__(...) -> object with .images``
                                  convention).
            bundle:               The panel's conditioning bundle.
            device:               Device the generator should live on.
            seed:                 Deterministic seed for this attempt.
            num_inference_steps:  Diffusion step count for this attempt.

        Returns:
            uint8 RGB ndarray of the generated panel.
        """
        generator = torch.Generator(device=device).manual_seed(seed)

        kwargs: dict[str, Any] = {
            "prompt": bundle.prompt,
            "negative_prompt": bundle.negative_prompt,
            "image": Image.fromarray(bundle.control_image),
            "controlnet_conditioning_scale": bundle.controlnet_conditioning_scale,
            "num_inference_steps": num_inference_steps,
            "guidance_scale": self._guidance_scale,
            "generator": generator,
        }
        if bundle.lora_path:
            pipeline.load_lora_weights(bundle.lora_path)
            kwargs["cross_attention_kwargs"] = {"scale": bundle.lora_scale}
        if bundle.ip_adapter_image is not None:
            kwargs["ip_adapter_image"] = Image.fromarray(bundle.ip_adapter_image)
            pipeline.set_ip_adapter_scale(bundle.ip_adapter_scale)

        output = pipeline(**kwargs)
        return np.array(output.images[0])
