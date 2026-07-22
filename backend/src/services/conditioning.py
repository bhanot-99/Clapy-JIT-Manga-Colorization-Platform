"""src/services/conditioning.py

Purpose: ConditioningMerger — combines the three conditioning signals the
         diffusion stage (P4.8, not yet built) needs per PRD F-2.7:
           1. Lineart lock — the (screentone-cleaned, text-protected) panel
              image itself, passed to ControlNet as the structural
              conditioning image.
           2. LoRA style vector — the anime's extracted Visual DNA
              (``DNAMetadata`` from dna_serializer.py) is folded into a
              text prompt describing the target palette, while the
              per-anime LoRA adapter path is passed through for the
              diffusion stage to load onto the UNet.
           3. IP-Adapter reference — the previously colorized panel (if
              any) is passed through as the IP-Adapter reference image,
              for cross-panel color consistency (PRD risk: "Color drift
              across panels").

         Produces a single ConditioningBundle — the exact kwargs shape the
         future diffusion_inference.py will pass into a
         StableDiffusionXLControlNetPipeline call.
PRD: F-2.7
Phase: P4.7
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.services.dna_serializer import DNAMetadata
from src.utils.exceptions import ValidationError

logger = structlog.get_logger()

_TOP_N_COLORS_IN_PROMPT = 3


@dataclass(frozen=True)
class ConditioningBundle:
    """Everything the diffusion stage needs to colorize one panel.

    Attributes:
        prompt:                        Positive text prompt, palette-aware.
        negative_prompt:               Fixed negative prompt steering away
                                        from monochrome/low-quality output.
        control_image:                 The panel image used as the
                                        ControlNet-lineart conditioning input.
        controlnet_conditioning_scale: How strongly ControlNet locks the
                                        line art structure, in [0, 2].
        lora_path:                     Path to the anime's ``.safetensors``
                                        LoRA weights, or ``None`` if this
                                        anime has no trained LoRA yet (the
                                        diffusion stage should skip
                                        ``load_lora_weights`` in that case).
        lora_scale:                    LoRA blend strength, 0.0 if
                                        *lora_path* is ``None``.
        ip_adapter_image:               The previous panel's colorized
                                        output, used as the IP-Adapter
                                        reference, or ``None`` for the
                                        first panel in a chapter (no
                                        predecessor to reference).
        ip_adapter_scale:               IP-Adapter blend strength, 0.0 if
                                        *ip_adapter_image* is ``None``.
    """

    prompt: str
    negative_prompt: str
    control_image: NDArray[Any]
    controlnet_conditioning_scale: float
    lora_path: str | None
    lora_scale: float
    ip_adapter_image: NDArray[Any] | None
    ip_adapter_scale: float


class ConditioningMerger:
    """Merges lineart, LoRA style vector, and IP-Adapter reference into one bundle.

    Args:
        controlnet_conditioning_scale: Defaults to
                                       ``settings.controlnet_conditioning_scale``.
        lora_scale:                    Defaults to ``settings.inference_lora_scale``.
        ip_adapter_scale:               Defaults to ``settings.ip_adapter_scale``.
        negative_prompt:                Defaults to
                                       ``settings.inference_negative_prompt``.

    Example::

        merger = ConditioningMerger()
        bundle = merger.build(
            panel_image=cleaned_panel,
            style_vector=dna_metadata,
            lora_path=anime_dna.lora_path,
            reference_panel=previous_panel_output,
        )
    """

    def __init__(
        self,
        controlnet_conditioning_scale: float | None = None,
        lora_scale: float | None = None,
        ip_adapter_scale: float | None = None,
        negative_prompt: str | None = None,
    ) -> None:
        settings = get_settings()
        self._controlnet_conditioning_scale = (
            controlnet_conditioning_scale
            if controlnet_conditioning_scale is not None
            else settings.controlnet_conditioning_scale
        )
        self._lora_scale = lora_scale if lora_scale is not None else settings.inference_lora_scale
        self._ip_adapter_scale = (
            ip_adapter_scale if ip_adapter_scale is not None else settings.ip_adapter_scale
        )
        self._negative_prompt = (
            negative_prompt if negative_prompt is not None else settings.inference_negative_prompt
        )
        self._log = logger.bind(service="ConditioningMerger")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(
        self,
        *,
        panel_image: NDArray[Any],
        style_vector: DNAMetadata,
        lora_path: str | None = None,
        reference_panel: NDArray[Any] | None = None,
    ) -> ConditioningBundle:
        """Build a :class:`ConditioningBundle` for one panel.

        Args:
            panel_image:     The (screentone-cleaned, text-protected) panel
                              to use as the ControlNet conditioning image.
            style_vector:    The anime's validated Visual DNA metadata.
            lora_path:       Path to this anime's trained LoRA weights, or
                              ``None`` if not yet trained.
            reference_panel: The previous panel's colorized output for
                              IP-Adapter conditioning, or ``None`` for the
                              first panel of a chapter.

        Returns:
            A populated :class:`ConditioningBundle`.

        Raises:
            ValidationError: If *panel_image* is None or not a numpy array.
        """
        if panel_image is None or not isinstance(panel_image, np.ndarray):
            raise ValidationError(
                "panel_image must be a numpy ndarray",
                detail={"type": type(panel_image).__name__},
            )

        prompt = self._build_prompt(style_vector)
        bundle = ConditioningBundle(
            prompt=prompt,
            negative_prompt=self._negative_prompt,
            control_image=panel_image,
            controlnet_conditioning_scale=self._controlnet_conditioning_scale,
            lora_path=lora_path,
            lora_scale=self._lora_scale if lora_path else 0.0,
            ip_adapter_image=reference_panel,
            ip_adapter_scale=self._ip_adapter_scale if reference_panel is not None else 0.0,
        )

        self._log.debug(
            "conditioning_built",
            anime_id=style_vector.anime_id,
            has_lora=lora_path is not None,
            has_ip_adapter_reference=reference_panel is not None,
        )
        return bundle

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_prompt(style_vector: DNAMetadata) -> str:
        """Build a palette-aware positive prompt from an anime's Visual DNA.

        Args:
            style_vector: The anime's validated Visual DNA metadata.

        Returns:
            A text prompt naming the top dominant colors by rank.
        """
        top_colors = sorted(style_vector.dominant_colors, key=lambda c: c.dominance_rank)[
            :_TOP_N_COLORS_IN_PROMPT
        ]
        palette = ", ".join(color.hex_code for color in top_colors)
        return (
            "full color anime illustration, vibrant cel shading, "
            f"dominant color palette {palette}, consistent character colors, "
            "clean line art, high quality"
        )
