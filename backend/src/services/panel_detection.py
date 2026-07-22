"""src/services/panel_detection.py

Purpose: PanelDetector — runs the YOLOv8 (Manga109 fine-tuned) panel
         detector over a full manga page and returns panel bounding boxes
         with confidences. If detection fails or finds nothing, falls back
         to treating the entire page as a single panel — the pipeline must
         always have at least one panel to run inference on, per PRD F-2.4
         and the project's fail-open architecture invariant.
PRD: F-2.4
Phase: P4.4
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.services.model_loader import ModelLoader
from src.utils.exceptions import ValidationError

logger = structlog.get_logger()


@dataclass(frozen=True)
class PanelBoundingBox:
    """One detected (or fallback) panel region.

    Attributes:
        panel_index: 0-based index, in detection order.
        x1, y1:      Top-left corner, in pixels.
        x2, y2:      Bottom-right corner, in pixels.
        confidence:  YOLO detection confidence in [0.0, 1.0]. 0.0 for the
                     whole-image fallback box (no real detection backs it).
    """

    panel_index: int
    x1: int
    y1: int
    x2: int
    y2: int
    confidence: float

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1


@dataclass(frozen=True)
class PanelDetectionResult:
    """Outcome of running panel detection on one page.

    Attributes:
        panels:        Detected (or fallback) panel boxes, at least one.
        fallback_used: True if the whole-page fallback was used instead of
                       real YOLOv8 detections (no panels found, or the
                       model raised an error).
        image_shape:   ``(H, W, C)`` of the input page.
    """

    panels: list[PanelBoundingBox]
    fallback_used: bool
    image_shape: tuple[int, ...]


class PanelDetector:
    """Detects manga panel boundaries with a whole-page fallback.

    Args:
        model:               Optional pre-loaded YOLO-like model, injected
                              in place of loading the real YOLOv8 weights
                              via *model_loader*. Tests pass a fake exposing
                              a ``predict(image, conf=...)`` method; production
                              code leaves this ``None``.
        model_loader:         Loader used to obtain the real model when
                              *model* is not injected. Defaults to a fresh
                              :class:`~src.services.model_loader.ModelLoader`.
        confidence_threshold: Minimum YOLO confidence to keep a detection.
                              Defaults to ``settings.panel_detection_confidence_threshold``.

    Example::

        detector = PanelDetector()
        result = detector.detect(page_bgr)
        for panel in result.panels:
            crop = page_bgr[panel.y1:panel.y2, panel.x1:panel.x2]
    """

    def __init__(
        self,
        model: Any | None = None,
        model_loader: ModelLoader | None = None,
        confidence_threshold: float | None = None,
    ) -> None:
        settings = get_settings()
        self._confidence_threshold = (
            confidence_threshold
            if confidence_threshold is not None
            else settings.panel_detection_confidence_threshold
        )
        self._injected_model = model
        self._model_loader = model_loader or ModelLoader()
        self._log = logger.bind(service="PanelDetector")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect(self, image: NDArray[Any]) -> PanelDetectionResult:
        """Detect panel bounding boxes on one manga page.

        Args:
            image: BGR (or RGB — channel order does not affect box
                   geometry) page ndarray, shape (H, W, 3).

        Returns:
            A :class:`PanelDetectionResult`. Never raises on a model
            inference failure — degrades to the whole-page fallback
            instead, per PRD F-2.4's fail-open design.

        Raises:
            ValidationError: If *image* is None, not a numpy array, or not
                              a 3-channel HxWx3 array (a caller bug, not a
                              model failure — this is not swallowed).
        """
        self._validate_image(image)

        try:
            model = self._injected_model or self._model_loader.load_panel_detector()
            results = model.predict(image, conf=self._confidence_threshold, verbose=False)
            panels = self._extract_boxes(results)
        except Exception as exc:
            self._log.error(
                "panel_detection_failed",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            return self._whole_image_fallback(image, reason=type(exc).__name__)

        if not panels:
            return self._whole_image_fallback(image, reason="no_panels_detected")

        self._log.info("panels_detected", count=len(panels))
        return PanelDetectionResult(panels=panels, fallback_used=False, image_shape=image.shape)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_image(image: NDArray[Any]) -> None:
        """Validate that *image* is a usable HxWx3 array.

        Args:
            image: The candidate page ndarray.

        Raises:
            ValidationError: If *image* is None, not a numpy ndarray, not
                              3-dimensional, or not 3-channel.
        """
        if image is None:
            raise ValidationError("image is None")
        if not isinstance(image, np.ndarray):
            raise ValidationError(
                f"image must be a numpy ndarray, got {type(image).__name__}",
                detail={"type": type(image).__name__},
            )
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValidationError(
                f"image must have shape (H, W, 3), got {image.shape}",
                detail={"shape": image.shape},
            )

    def _extract_boxes(self, results: Any) -> list[PanelBoundingBox]:
        """Convert ultralytics-style ``Results`` into :class:`PanelBoundingBox` list.

        Args:
            results: The return value of ``model.predict(...)`` — a list-like
                     of result objects, each with a ``.boxes`` attribute
                     exposing ``.xyxy`` and ``.conf`` arrays (the standard
                     ultralytics ``Results`` shape).

        Returns:
            Panel boxes ordered by descending confidence.
        """
        raw_boxes: list[tuple[float, float, float, float, float]] = []
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            xyxy = self._to_list(boxes.xyxy)
            confs = self._to_list(boxes.conf)
            for (x1, y1, x2, y2), conf in zip(xyxy, confs, strict=False):
                raw_boxes.append((float(x1), float(y1), float(x2), float(y2), float(conf)))

        raw_boxes.sort(key=lambda b: b[4], reverse=True)
        return [
            PanelBoundingBox(
                panel_index=idx,
                x1=int(round(x1)),
                y1=int(round(y1)),
                x2=int(round(x2)),
                y2=int(round(y2)),
                confidence=conf,
            )
            for idx, (x1, y1, x2, y2, conf) in enumerate(raw_boxes)
        ]

    @staticmethod
    def _to_list(value: Any) -> list[Any]:
        """Normalize a torch tensor / numpy array / plain list to a Python list.

        Args:
            value: A ``torch.Tensor``, ``numpy.ndarray``, or already-list-like
                   value (test fakes may pass plain lists directly).

        Returns:
            A plain Python list.
        """
        if hasattr(value, "tolist"):
            return list(value.tolist())
        return list(value)

    def _whole_image_fallback(self, image: NDArray[Any], reason: str) -> PanelDetectionResult:
        """Build a single-panel result covering the entire page.

        Args:
            image:  The original page ndarray.
            reason: Short machine-readable reason for the fallback, logged
                    for observability.

        Returns:
            A :class:`PanelDetectionResult` with exactly one fallback panel.
        """
        height, width = image.shape[0], image.shape[1]
        self._log.warning("panel_detection_fallback", reason=reason, width=width, height=height)
        fallback_panel = PanelBoundingBox(
            panel_index=0,
            x1=0,
            y1=0,
            x2=width,
            y2=height,
            confidence=0.0,
        )
        return PanelDetectionResult(
            panels=[fallback_panel],
            fallback_used=True,
            image_shape=image.shape,
        )
