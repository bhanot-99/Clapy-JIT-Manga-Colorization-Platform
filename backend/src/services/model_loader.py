"""src/services/model_loader.py

Purpose: ModelLoader — loads the three models the inference pipeline needs
         (SDXL + ControlNet-lineart combined diffusion pipeline, and the
         YOLOv8 panel detector), with GPU-first / CPU-fallback device
         selection per PRD F-2.2: try CUDA + float16 first, fall back to
         CPU + float32 if no CUDA device is available or if moving the
         model to the GPU raises an out-of-memory error.

         Each model is loaded at most once per ModelLoader instance and
         cached for the instance's lifetime — callers (a GPU worker
         process, or a test) are expected to construct one ModelLoader and
         reuse it, rather than this module holding a process-wide global
         singleton (Architecture.md §5.1: "No global singletons except
         engine, celery_app, redis_pool").

         Both loaders accept an optional factory override so tests can
         substitute a lightweight fake instead of downloading the real
         multi-gigabyte SDXL/ControlNet checkpoints or YOLOv8 weights —
         the same dependency-injection pattern used by
         ``LoRATrainer(pipeline=...)`` in Phase 3.
PRD: F-2.2
Phase: P4.1
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import structlog
import torch

from src.config.settings import get_settings
from src.utils.exceptions import GPUError

logger = structlog.get_logger()

PipelineFactory = Callable[[], Any]
YOLOFactory = Callable[[], Any]


class ModelLoader:
    """Loads and caches the SDXL+ControlNet pipeline and the YOLOv8 detector.

    Args:
        sdxl_model_name:       Base SDXL checkpoint id. Defaults to
                                ``settings.sdxl_model_name``.
        controlnet_model_name: ControlNet (lineart) checkpoint id. Defaults
                                to ``settings.controlnet_model_name``.
        yolo_model_name:       YOLOv8 weights file/id. Defaults to
                                ``settings.yolo_model_name``.
        pipeline_factory:      Optional override that constructs the raw
                                (not-yet-placed-on-device) diffusion
                                pipeline object in place of the real
                                ``StableDiffusionXLControlNetPipeline.from_pretrained``
                                call. Production code leaves this ``None``;
                                tests inject a small fake so no checkpoint
                                download is required.
        yolo_factory:           Optional override that constructs the raw
                                YOLO model object in place of the real
                                ``ultralytics.YOLO(...)`` call.

    Example::

        loader = ModelLoader()
        pipeline = loader.load_diffusion_pipeline()
        detector = loader.load_panel_detector()
    """

    def __init__(
        self,
        sdxl_model_name: str | None = None,
        controlnet_model_name: str | None = None,
        yolo_model_name: str | None = None,
        pipeline_factory: PipelineFactory | None = None,
        yolo_factory: YOLOFactory | None = None,
    ) -> None:
        settings = get_settings()
        self._sdxl_model_name = sdxl_model_name or settings.sdxl_model_name
        self._controlnet_model_name = controlnet_model_name or settings.controlnet_model_name
        self._yolo_model_name = yolo_model_name or settings.yolo_model_name
        self._pipeline_factory = pipeline_factory or self._default_pipeline_factory
        self._yolo_factory = yolo_factory or self._default_yolo_factory

        self._pipeline: Any | None = None
        self._yolo: Any | None = None
        self._pipeline_device: str | None = None
        self._pipeline_dtype: str | None = None

        self._log = logger.bind(service="ModelLoader")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_diffusion_pipeline(self, *, force_reload: bool = False) -> Any:
        """Load (or return the cached) SDXL + ControlNet-lineart pipeline.

        Attempts CUDA + float16 first. Falls back to CPU + float32 if no
        CUDA device is visible, or if placing the pipeline on the GPU
        raises ``torch.cuda.OutOfMemoryError`` — per PRD F-2.2 and the
        project's "fail open" architecture invariant.

        Args:
            force_reload: If True, discard any cached pipeline and reload.

        Returns:
            The loaded pipeline object, already moved to its resolved device.

        Raises:
            GPUError: If the pipeline still OOMs after falling back to CPU
                      (i.e. the fallback itself failed — an unexpected,
                      unrecoverable condition).
        """
        if self._pipeline is not None and not force_reload:
            return self._pipeline

        raw_pipeline = self._pipeline_factory()
        device, dtype_name = self._place_on_best_device(raw_pipeline, label="diffusion_pipeline")

        self._pipeline = raw_pipeline
        self._pipeline_device = device
        self._pipeline_dtype = dtype_name
        self._log.info(
            "diffusion_pipeline_loaded",
            sdxl_model_name=self._sdxl_model_name,
            controlnet_model_name=self._controlnet_model_name,
            device=device,
            dtype=dtype_name,
        )
        return self._pipeline

    def load_panel_detector(self, *, force_reload: bool = False) -> Any:
        """Load (or return the cached) YOLOv8 panel detector.

        Args:
            force_reload: If True, discard any cached detector and reload.

        Returns:
            The loaded YOLO model object.
        """
        if self._yolo is not None and not force_reload:
            return self._yolo

        model = self._yolo_factory()
        device = "cuda" if torch.cuda.is_available() else "cpu"
        try:
            model.to(device)
        except AttributeError:
            # Fakes used in tests may not implement .to(); real
            # ultralytics.YOLO instances always do.
            pass

        self._yolo = model
        self._log.info(
            "panel_detector_loaded",
            yolo_model_name=self._yolo_model_name,
            device=device,
        )
        return self._yolo

    def unload(self) -> None:
        """Drop cached model references and release GPU memory.

        Useful between test cases and as a manual recovery step after a
        GPU alert (paired with ``GPUMonitor.empty_cache``).
        """
        self._pipeline = None
        self._yolo = None
        self._pipeline_device = None
        self._pipeline_dtype = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        self._log.info("model_loader_unloaded")

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def pipeline_device(self) -> str | None:
        """Device the diffusion pipeline is currently loaded on, if loaded.

        Returns:
            ``"cuda"``, ``"cpu"``, or ``None`` if not yet loaded.
        """
        return self._pipeline_device

    @property
    def pipeline_dtype(self) -> str | None:
        """Torch dtype name the diffusion pipeline is currently using, if loaded.

        Returns:
            ``"float16"``, ``"float32"``, or ``None`` if not yet loaded.
        """
        return self._pipeline_dtype

    # ------------------------------------------------------------------
    # Private: default factories (real, expensive — overridden in tests)
    # ------------------------------------------------------------------

    def _default_pipeline_factory(self) -> Any:
        """Construct the real SDXL + ControlNet-lineart pipeline.

        Returns:
            A ``diffusers.StableDiffusionXLControlNetPipeline`` on CPU with
            float32 weights — device placement happens separately in
            :meth:`_place_on_best_device` so the OOM-fallback path is shared
            with the injected-factory (test) case.
        """
        from diffusers import ControlNetModel, StableDiffusionXLControlNetPipeline

        controlnet = ControlNetModel.from_pretrained(
            self._controlnet_model_name,
            torch_dtype=torch.float32,
        )
        return StableDiffusionXLControlNetPipeline.from_pretrained(
            self._sdxl_model_name,
            controlnet=controlnet,
            torch_dtype=torch.float32,
            use_safetensors=True,
        )

    def _default_yolo_factory(self) -> Any:
        """Construct the real YOLOv8 panel detector.

        Returns:
            An ``ultralytics.YOLO`` model instance.
        """
        import ultralytics

        YOLO = ultralytics.YOLO  # type: ignore[attr-defined]  # no py.typed __all__ export

        return YOLO(self._yolo_model_name)

    # ------------------------------------------------------------------
    # Private: device placement with CPU fallback
    # ------------------------------------------------------------------

    def _place_on_best_device(self, pipeline: Any, label: str) -> tuple[str, str]:
        """Move *pipeline* onto CUDA+float16 if possible, else CPU+float32.

        Args:
            pipeline: The freshly-constructed pipeline object to place.
            label:    Short label used in log events (e.g. ``"diffusion_pipeline"``).

        Returns:
            ``(device, dtype_name)`` actually used.

        Raises:
            GPUError: If the CPU fallback itself raises an OOM (unexpected —
                      CPU "OOM" surfaces as a regular ``MemoryError``, not a
                      CUDA error, so this only fires for a genuinely
                      unrecoverable state).
        """
        if not torch.cuda.is_available():
            self._log.warning(
                f"{label}_cpu_fallback",
                reason="No CUDA device available.",
            )
            return self._to_cpu_float32(pipeline)

        try:
            pipeline.to("cuda", torch.float16)
            return "cuda", "float16"
        except torch.cuda.OutOfMemoryError:
            self._log.warning(
                f"{label}_oom_cpu_fallback",
                reason="CUDA OOM while placing model on GPU.",
            )
            torch.cuda.empty_cache()
            return self._to_cpu_float32(pipeline)

    @staticmethod
    def _to_cpu_float32(pipeline: Any) -> tuple[str, str]:
        """Move *pipeline* to CPU with float32 weights.

        Args:
            pipeline: The pipeline object to place.

        Returns:
            ``("cpu", "float32")``.

        Raises:
            GPUError: If even the CPU placement fails (unrecoverable).
        """
        try:
            pipeline.to("cpu", torch.float32)
        except Exception as exc:
            raise GPUError(
                f"Failed to place model on CPU fallback device: {exc}",
                detail={"error_type": type(exc).__name__},
            ) from exc
        return "cpu", "float32"
