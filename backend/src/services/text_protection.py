"""src/services/text_protection.py

Purpose: TextProtector — runs Tesseract OCR over a panel to locate speech
         bubble / caption text, builds a binary mask over those regions,
         and can apply a white overlay so the diffusion stage never
         recolors the text itself (PRD F-2.5). The mask is also what the
         post-processing stage (P4.9, page_assembly.py) will need to
         re-composite the original crisp text back onto the colorized
         output.
PRD: F-2.5
Phase: P4.5
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.utils.exceptions import TextDetectionError, ValidationError

logger = structlog.get_logger()


@dataclass(frozen=True)
class TextRegion:
    """One detected text region.

    Attributes:
        x, y, w, h: Bounding box in pixels (top-left corner + size).
        confidence: Tesseract per-word confidence, 0-100 scale.
        text:       The recognized text (kept for debugging/audit only —
                    never used downstream for anything semantic).
    """

    x: int
    y: int
    w: int
    h: int
    confidence: float
    text: str


@dataclass(frozen=True)
class TextMaskResult:
    """Outcome of running text detection on one panel.

    Attributes:
        mask:          uint8 ndarray, same (H, W) as the input panel.
                       255 = protected text region, 0 = background.
        regions:       Individual detected text regions backing the mask.
        text_detected: True if at least one region passed the confidence
                       threshold.
    """

    mask: NDArray[Any]
    regions: list[TextRegion]
    text_detected: bool


class TextProtector:
    """Detects speech-bubble text and builds a protection mask via Tesseract.

    Args:
        min_confidence: Tesseract per-word confidence (0-100) below which a
                        detection is discarded as noise. Defaults to
                        ``settings.text_detection_min_confidence``.
        dilation_px:    Mask dilation radius in pixels, so the protected
                        region comfortably covers anti-aliased glyph edges
                        rather than clipping them. Defaults to
                        ``settings.text_mask_dilation_px``.

    Example::

        protector = TextProtector()
        result = protector.detect_and_mask(panel_rgb)
        safe_input = TextProtector.apply_white_overlay(panel_rgb, result.mask)
    """

    def __init__(
        self,
        min_confidence: float | None = None,
        dilation_px: int | None = None,
    ) -> None:
        settings = get_settings()
        self._min_confidence = (
            min_confidence if min_confidence is not None else settings.text_detection_min_confidence
        )
        self._dilation_px = (
            dilation_px if dilation_px is not None else settings.text_mask_dilation_px
        )
        self._log = logger.bind(service="TextProtector")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect_and_mask(self, image: NDArray[Any]) -> TextMaskResult:
        """Run OCR over *image* and build a binary text-protection mask.

        Args:
            image: RGB (or grayscale) panel ndarray.

        Returns:
            A :class:`TextMaskResult`. If no text is detected, the mask is
            all-zero and ``text_detected`` is False — this is a normal,
            expected outcome for text-free panels, not an error.

        Raises:
            ValidationError:    If *image* is None, not a numpy array, or
                                 has an unsupported number of dimensions.
            TextDetectionError: If Tesseract itself cannot run (binary
                                 missing, corrupt install, or an
                                 unexpected OCR engine error).
        """
        self._validate_image(image)

        try:
            data = self._run_ocr(image)
        except TextDetectionError:
            raise
        except Exception as exc:
            self._log.error(
                "text_detection_failed",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise TextDetectionError(
                f"Tesseract OCR failed: {exc}",
                detail={"error_type": type(exc).__name__},
            ) from exc

        regions = self._extract_regions(data)
        height, width = image.shape[0], image.shape[1]
        mask = self._build_mask((height, width), regions)

        self._log.info(
            "text_detection_completed",
            region_count=len(regions),
            text_detected=bool(regions),
        )
        return TextMaskResult(mask=mask, regions=regions, text_detected=bool(regions))

    @staticmethod
    def apply_white_overlay(image: NDArray[Any], mask: NDArray[Any]) -> NDArray[Any]:
        """Paint protected text regions white so diffusion leaves them untouched.

        Args:
            image: The panel ndarray to overlay (RGB or grayscale).
            mask:  A boolean-like mask from :meth:`detect_and_mask`, same
                   (H, W) as *image*; non-zero pixels are painted white.

        Returns:
            A copy of *image* with masked regions set to white (255).

        Raises:
            ValidationError: If *mask* shape doesn't match *image*'s
                              spatial dimensions.
        """
        if mask.shape[:2] != image.shape[:2]:
            raise ValidationError(
                f"mask shape {mask.shape} does not match image shape {image.shape}",
                detail={"mask_shape": mask.shape, "image_shape": image.shape},
            )
        out = image.copy()
        out[mask.astype(bool)] = 255
        return out

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_image(image: NDArray[Any]) -> None:
        """Validate that *image* is a usable 2-D or 3-D array.

        Args:
            image: The candidate panel ndarray.

        Raises:
            ValidationError: If *image* is None, not a numpy ndarray, or
                              has fewer than 2 or more than 3 dimensions.
        """
        if image is None:
            raise ValidationError("image is None")
        if not isinstance(image, np.ndarray):
            raise ValidationError(
                f"image must be a numpy ndarray, got {type(image).__name__}",
                detail={"type": type(image).__name__},
            )
        if image.ndim not in (2, 3):
            raise ValidationError(
                f"image must be 2-D (grayscale) or 3-D (color), got ndim={image.ndim}",
                detail={"shape": image.shape},
            )

    def _run_ocr(self, image: NDArray[Any]) -> dict[str, list[Any]]:
        """Run ``pytesseract.image_to_data`` over *image*.

        Factored into its own method so tests can monkeypatch it directly
        without needing the real ``tesseract`` binary installed.

        Args:
            image: The panel ndarray to OCR.

        Returns:
            The raw Tesseract data dict (``Output.DICT`` format).

        Raises:
            TextDetectionError: If the ``tesseract`` binary is not found.
        """
        import pytesseract

        try:
            result: dict[str, list[Any]] = pytesseract.image_to_data(
                image, output_type=pytesseract.Output.DICT
            )
            return result
        except pytesseract.TesseractNotFoundError as exc:
            raise TextDetectionError(
                "The `tesseract` binary is not installed or not on PATH.",
                detail={"error_type": type(exc).__name__},
            ) from exc

    def _extract_regions(self, data: dict[str, list[Any]]) -> list[TextRegion]:
        """Filter Tesseract's raw word-level data down to confident text regions.

        Args:
            data: Raw ``pytesseract.image_to_data`` output dict.

        Returns:
            Regions whose confidence >= *min_confidence* and whose
            recognized text is non-empty after stripping whitespace.
        """
        regions: list[TextRegion] = []
        texts = data.get("text", [])
        for i, text in enumerate(texts):
            stripped = text.strip()
            if not stripped:
                continue
            confidence = float(data["conf"][i])
            if confidence < self._min_confidence:
                continue
            regions.append(
                TextRegion(
                    x=int(data["left"][i]),
                    y=int(data["top"][i]),
                    w=int(data["width"][i]),
                    h=int(data["height"][i]),
                    confidence=confidence,
                    text=stripped,
                )
            )
        return regions

    def _build_mask(
        self,
        shape_hw: tuple[int, int],
        regions: list[TextRegion],
    ) -> NDArray[Any]:
        """Rasterize *regions* into a dilated binary mask.

        Args:
            shape_hw: ``(H, W)`` of the source image.
            regions:  Confident text regions to draw.

        Returns:
            uint8 ndarray of shape *shape_hw*; 255 inside (dilated) text
            regions, 0 elsewhere.
        """
        mask: NDArray[Any] = np.zeros(shape_hw, dtype=np.uint8)
        for region in regions:
            cv2.rectangle(
                mask,
                (region.x, region.y),
                (region.x + region.w, region.y + region.h),
                255,
                thickness=-1,
            )
        if regions and self._dilation_px > 0:
            kernel = np.ones((self._dilation_px, self._dilation_px), np.uint8)
            mask = cv2.dilate(mask, kernel)
        return mask
