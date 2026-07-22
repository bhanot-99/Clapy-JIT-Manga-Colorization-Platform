"""src/services/inference_pipeline.py

Purpose: InferencePipeline — the state machine that drives one page
         through colorization, per PRD F-2.1:

             INITIALIZED -> PANEL_SEGMENTATION -> TEXT_PROTECTION ->
             SCREENTONE_FILTERING -> CONDITIONING -> INFERENCE ->
             POST_PROCESSING -> COMPLETED

         The first five states are wired to real stage implementations
         (PanelDetector P4.4, TextProtector P4.5, ScreentoneFilter P4.6,
         ConditioningMerger P4.7). INFERENCE and POST_PROCESSING are
         exposed as injectable callables (``diffusion_fn``,
         ``post_process_fn``) with no default, on purpose — this keeps
         constructing a bare ``InferencePipeline()`` cheap and GPU-free
         for testing, and keeps the state machine decoupled from the
         concrete (and expensive) DiffusionInference (P4.8) /
         PageAssembler (P4.9) implementations. Calling ``run()`` without
         them configured raises a clear ``InferenceError`` naming the
         missing phase step rather than silently no-op'ing or faking
         output. The real caller that wires both in (the eventual Phase
         5.2 ``colorization.py`` Celery task) is expected to pass
         ``diffusion_fn=DiffusionInference().colorize_panel`` (adapted to
         this module's ``DiffusionFn`` signature) and
         ``post_process_fn=PageAssembler().assemble``.

         Per-panel diffusion failures are retried up to
         ``max_panel_retries`` times and then gracefully degrade to that
         panel's original B&W crop instead of aborting the page (PRD
         F-2.11, P4.12) — implemented directly in ``_run_inference``,
         since it's specifically about the INFERENCE stage's behavior,
         not a generic wrapper around the whole pipeline. Any other stage
         exception (validation failures, a misconfigured/missing
         ``diffusion_fn``/``post_process_fn``, or an unexpected exception
         from ``post_process_fn`` itself) still sets ``context.state =
         FAILED`` and re-raises unchanged — those are configuration or
         page-level failures, not per-panel ones, so there's nothing safe
         to gracefully degrade to.
PRD: F-2.1
Phase: P4.3
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.services.conditioning import ConditioningBundle, ConditioningMerger
from src.services.dna_serializer import DNAMetadata
from src.services.panel_detection import PanelBoundingBox, PanelDetectionResult, PanelDetector
from src.services.screentone_filter import ScreentoneFilter, ScreentoneFilterResult
from src.services.text_protection import TextMaskResult, TextProtector
from src.utils.exceptions import InferenceError, ValidationError

logger = structlog.get_logger()


class PipelineState(str, Enum):
    """States of the per-page colorization state machine (PRD F-2.1)."""

    INITIALIZED = "initialized"
    PANEL_SEGMENTATION = "panel_segmentation"
    TEXT_PROTECTION = "text_protection"
    SCREENTONE_FILTERING = "screentone_filtering"
    CONDITIONING = "conditioning"
    INFERENCE = "inference"
    POST_PROCESSING = "post_processing"
    COMPLETED = "completed"
    FAILED = "failed"


# The happy-path order PRD F-2.1 specifies. Exposed for tests/observability;
# `run()` always executes it linearly rather than consulting this table, but
# keeping it as data (not just prose in a docstring) lets tests assert the
# pipeline's contract stays in sync with the PRD.
STATE_ORDER: tuple[PipelineState, ...] = (
    PipelineState.INITIALIZED,
    PipelineState.PANEL_SEGMENTATION,
    PipelineState.TEXT_PROTECTION,
    PipelineState.SCREENTONE_FILTERING,
    PipelineState.CONDITIONING,
    PipelineState.INFERENCE,
    PipelineState.POST_PROCESSING,
    PipelineState.COMPLETED,
)


@dataclass
class PanelState:
    """Per-panel intermediate state as it moves through the pipeline.

    Attributes:
        panel:             The detected (or fallback) panel bounding box.
        text_mask:         Set after TEXT_PROTECTION.
        screentone_result: Set after SCREENTONE_FILTERING.
        conditioning:      Set after CONDITIONING.
        colorized:         Set after INFERENCE (requires a diffusion_fn).
        fallback_used:     True if diffusion failed on every retry and
                           ``colorized`` was set to the original B&W crop
                           instead (PRD F-2.11, P4.12).
    """

    panel: PanelBoundingBox
    text_mask: TextMaskResult | None = None
    screentone_result: ScreentoneFilterResult | None = None
    conditioning: ConditioningBundle | None = None
    colorized: NDArray[Any] | None = None
    fallback_used: bool = False


@dataclass
class InferenceContext:
    """Mutable state threaded through one page's run of the pipeline.

    Attributes:
        anime_id:                Identifier of the anime series (logging/audit only).
        chapter:                 Chapter identifier (logging/audit only).
        page:                    Page identifier (logging/audit only).
        page_image:               Full B&W page, shape (H, W, 3).
        style_vector:             The anime's validated Visual DNA metadata,
                                  loaded upstream by the caller.
        lora_path:                Path to the anime's trained LoRA weights,
                                  or ``None`` if not yet trained.
        initial_reference_panel:  Optional IP-Adapter reference for the
                                  first panel (e.g. the previous page's
                                  last colorized panel), or ``None``.
        state:                    Current :class:`PipelineState`.
        panel_detection:          Set after PANEL_SEGMENTATION.
        panels:                   Per-panel state, populated after
                                  PANEL_SEGMENTATION.
        final_page:                Set after POST_PROCESSING (requires a
                                  post_process_fn).
        error:                    Human-readable failure reason, set only
                                  when ``state is PipelineState.FAILED``.
    """

    anime_id: str
    chapter: str
    page: str
    page_image: NDArray[Any]
    style_vector: DNAMetadata
    lora_path: str | None = None
    initial_reference_panel: NDArray[Any] | None = None
    state: PipelineState = PipelineState.INITIALIZED
    panel_detection: PanelDetectionResult | None = None
    panels: list[PanelState] = field(default_factory=list)
    final_page: NDArray[Any] | None = None
    error: str | None = None


DiffusionFn = Callable[[PanelState, InferenceContext], NDArray[Any]]
PostProcessFn = Callable[[InferenceContext], NDArray[Any]]


class InferencePipeline:
    """Drives one page through the PRD F-2.1 colorization state machine.

    Args:
        panel_detector:   Defaults to a fresh :class:`PanelDetector`.
        text_protector:   Defaults to a fresh :class:`TextProtector`.
        screentone_filter: Defaults to a fresh :class:`ScreentoneFilter`.
        conditioner:       Defaults to a fresh :class:`ConditioningMerger`.
        diffusion_fn:      Callable that colorizes one panel, invoked
                           during INFERENCE. ``None`` until P4.8 exists —
                           calling :meth:`run` without one raises.
        post_process_fn:   Callable that reassembles the full page,
                           invoked during POST_PROCESSING. ``None`` until
                           P4.9 exists — calling :meth:`run` without one raises.
        max_panel_retries: Max diffusion attempts per panel before falling
                           back to the original B&W crop for that panel
                           (PRD F-2.11). Defaults to
                           ``settings.inference_max_panel_retries``.

    Example::

        pipeline = InferencePipeline()
        context = InferenceContext(
            anime_id="bluelock", chapter="5", page="1",
            page_image=page_bgr, style_vector=dna_metadata,
        )
        try:
            pipeline.run(context)
        except InferenceError:
            # INFERENCE/POST_PROCESSING aren't built yet (Phase 4.8/4.9) —
            # context.panels[*].conditioning is still available for inspection.
            ...
    """

    def __init__(
        self,
        panel_detector: PanelDetector | None = None,
        text_protector: TextProtector | None = None,
        screentone_filter: ScreentoneFilter | None = None,
        conditioner: ConditioningMerger | None = None,
        diffusion_fn: DiffusionFn | None = None,
        post_process_fn: PostProcessFn | None = None,
        max_panel_retries: int | None = None,
    ) -> None:
        settings = get_settings()
        self._panel_detector = panel_detector or PanelDetector()
        self._text_protector = text_protector or TextProtector()
        self._screentone_filter = screentone_filter or ScreentoneFilter()
        self._conditioner = conditioner or ConditioningMerger()
        self._diffusion_fn = diffusion_fn
        self._post_process_fn = post_process_fn
        self._max_panel_retries = (
            max_panel_retries
            if max_panel_retries is not None
            else settings.inference_max_panel_retries
        )
        self._log = logger.bind(service="InferencePipeline")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, context: InferenceContext) -> InferenceContext:
        """Advance *context* through every pipeline stage in order.

        Args:
            context: The page-level context to process, mutated in place
                     and also returned for convenience.

        Returns:
            The same *context*, with ``state is PipelineState.COMPLETED``
            and all intermediate fields populated on success.

        Raises:
            ValidationError: If *context.page_image* is None or malformed.
            InferenceError:  If INFERENCE or POST_PROCESSING is reached
                              without the corresponding callable configured,
                              or if any stage raises. In every failure case
                              ``context.state`` is set to
                              :class:`PipelineState.FAILED` and
                              ``context.error`` is populated before re-raising.
        """
        self._validate_context(context)
        log = self._log.bind(anime_id=context.anime_id, chapter=context.chapter, page=context.page)
        log.info("inference_pipeline_started")

        try:
            self._run_panel_segmentation(context)
            self._run_text_protection(context)
            self._run_screentone_filtering(context)
            self._run_conditioning(context)
            self._run_inference(context)
            self._run_post_processing(context)
            context.state = PipelineState.COMPLETED
            log.info("inference_pipeline_completed", panel_count=len(context.panels))
            return context
        except Exception as exc:
            context.state = PipelineState.FAILED
            context.error = str(exc)
            log.error(
                "inference_pipeline_failed",
                failed_at=context.state.value,
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise

    # ------------------------------------------------------------------
    # Private: stages
    # ------------------------------------------------------------------

    def _run_panel_segmentation(self, context: InferenceContext) -> None:
        """PANEL_SEGMENTATION: detect panel bounding boxes on the full page."""
        context.state = PipelineState.PANEL_SEGMENTATION
        result = self._panel_detector.detect(context.page_image)
        context.panel_detection = result
        context.panels = [PanelState(panel=box) for box in result.panels]
        self._log.debug(
            "stage_completed",
            state=context.state.value,
            panel_count=len(context.panels),
            fallback_used=result.fallback_used,
        )

    def _run_text_protection(self, context: InferenceContext) -> None:
        """TEXT_PROTECTION: mask speech-bubble text in each panel crop."""
        context.state = PipelineState.TEXT_PROTECTION
        for panel_state in context.panels:
            crop = self._crop(context.page_image, panel_state.panel)
            panel_state.text_mask = self._text_protector.detect_and_mask(crop)
        self._log.debug("stage_completed", state=context.state.value)

    def _run_screentone_filtering(self, context: InferenceContext) -> None:
        """SCREENTONE_FILTERING: remove halftone dot patterns per panel."""
        context.state = PipelineState.SCREENTONE_FILTERING
        for panel_state in context.panels:
            crop = self._crop(context.page_image, panel_state.panel)
            panel_state.screentone_result = self._screentone_filter.apply(crop)
        self._log.debug("stage_completed", state=context.state.value)

    def _run_conditioning(self, context: InferenceContext) -> None:
        """CONDITIONING: merge lineart + LoRA style vector + IP-Adapter reference.

        Chains each panel's cleaned (pre-diffusion) image forward as the
        next panel's IP-Adapter reference (falling back to
        ``context.initial_reference_panel`` for the first panel). This is
        a same-page, same-pass approximation — panels are conditioned
        before any of them have been colorized, so there's no real
        colorized output yet to reference; true cross-panel consistency
        additionally relies on the shared per-anime LoRA style vector
        already baked into every panel's prompt.
        """
        context.state = PipelineState.CONDITIONING
        reference = context.initial_reference_panel
        for panel_state in context.panels:
            assert panel_state.screentone_result is not None  # set by the prior stage
            panel_image = panel_state.screentone_result.filtered
            panel_state.conditioning = self._conditioner.build(
                panel_image=panel_image,
                style_vector=context.style_vector,
                lora_path=context.lora_path,
                reference_panel=reference,
            )
            reference = panel_image
        self._log.debug("stage_completed", state=context.state.value)

    def _run_inference(self, context: InferenceContext) -> None:
        """INFERENCE: run diffusion on each panel's conditioning bundle.

        Each panel gets up to ``max_panel_retries`` diffusion attempts; if
        all attempts fail, that panel's ``colorized`` output falls back to
        its original B&W crop rather than aborting the whole page (PRD
        F-2.11 — graceful degradation, not a pipeline-level failure). Only
        a missing ``diffusion_fn`` itself (a wiring bug, not a transient
        failure) aborts the stage.

        Raises:
            InferenceError: If no ``diffusion_fn`` was configured — this
                             stage isn't implemented until P4.8.
        """
        context.state = PipelineState.INFERENCE
        if self._diffusion_fn is None:
            raise InferenceError(
                "InferencePipeline reached INFERENCE but no diffusion_fn was "
                "configured; diffusion_inference.py (Phase 4.8) is not yet built.",
                detail={"state": context.state.value},
            )
        for panel_state in context.panels:
            assert panel_state.conditioning is not None  # set by the prior stage
            panel_state.colorized = self._colorize_with_retry(panel_state, context)
        self._log.debug("stage_completed", state=context.state.value)

    def _colorize_with_retry(
        self,
        panel_state: PanelState,
        context: InferenceContext,
    ) -> NDArray[Any]:
        """Run ``diffusion_fn`` for one panel, retrying, then falling back to B&W.

        Diffusion retries are not network calls, so unlike
        ``src/utils/retry.py`` there is no exponential backoff here — each
        attempt is an independent, immediate GPU inference call.

        Args:
            panel_state: The panel to colorize; ``fallback_used`` is set on it
                        if every attempt fails.
            context:     The page-level context, passed through to ``diffusion_fn``.

        Returns:
            The diffusion output, or the panel's original B&W crop if every
            attempt failed.
        """
        assert self._diffusion_fn is not None  # checked by the caller
        last_exc: Exception | None = None

        for attempt in range(self._max_panel_retries):
            try:
                return self._diffusion_fn(panel_state, context)
            except Exception as exc:
                last_exc = exc
                self._log.warning(
                    "panel_inference_attempt_failed",
                    panel_index=panel_state.panel.panel_index,
                    attempt=attempt + 1,
                    max_retries=self._max_panel_retries,
                    error=str(exc),
                    error_type=type(exc).__name__,
                )

        self._log.error(
            "panel_inference_fallback_to_bw",
            panel_index=panel_state.panel.panel_index,
            error=str(last_exc) if last_exc else None,
            error_type=type(last_exc).__name__ if last_exc else None,
        )
        panel_state.fallback_used = True
        return self._crop(context.page_image, panel_state.panel)

    def _run_post_processing(self, context: InferenceContext) -> None:
        """POST_PROCESSING: reassemble panels into the final colorized page.

        Raises:
            InferenceError: If no ``post_process_fn`` was configured — this
                             stage isn't implemented until P4.9.
        """
        context.state = PipelineState.POST_PROCESSING
        if self._post_process_fn is None:
            raise InferenceError(
                "InferencePipeline reached POST_PROCESSING but no "
                "post_process_fn was configured; page_assembly.py "
                "(Phase 4.9) is not yet built.",
                detail={"state": context.state.value},
            )
        context.final_page = self._post_process_fn(context)
        self._log.debug("stage_completed", state=context.state.value)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_context(context: InferenceContext) -> None:
        """Validate that *context* has a usable page image.

        Args:
            context: The context to validate.

        Raises:
            ValidationError: If ``page_image`` is None, not a numpy array,
                              or not a 3-channel HxWx3 array.
        """
        image = context.page_image
        if image is None:
            raise ValidationError("context.page_image is None")
        if not isinstance(image, np.ndarray):
            raise ValidationError(
                f"context.page_image must be a numpy ndarray, got {type(image).__name__}",
                detail={"type": type(image).__name__},
            )
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValidationError(
                f"context.page_image must have shape (H, W, 3), got {image.shape}",
                detail={"shape": image.shape},
            )

    @staticmethod
    def _crop(image: NDArray[Any], panel: PanelBoundingBox) -> NDArray[Any]:
        """Crop *image* to *panel*'s bounding box.

        Args:
            image: The full page image.
            panel: The panel bounding box to crop to.

        Returns:
            A view into *image* restricted to the panel region.
        """
        return image[panel.y1 : panel.y2, panel.x1 : panel.x2]
