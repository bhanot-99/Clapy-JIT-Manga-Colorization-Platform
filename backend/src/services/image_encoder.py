"""src/services/image_encoder.py

Purpose: ImageEncoder — encodes a finished, assembled page as WebP for
         delivery/caching, per PRD F-2.10: quality 85, method 6, targeting
         200-400 KB/page. Falling outside the target size range is logged
         but not an error — it's an observability signal, not a hard
         requirement (page content varies too much to guarantee it).
PRD: F-2.10
Phase: P4.10
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray
from PIL import Image

from src.config.settings import get_settings
from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()


@dataclass(frozen=True)
class EncodedImage:
    """Result of encoding one page to WebP.

    Attributes:
        data:        Raw WebP-encoded bytes.
        size_bytes:  ``len(data)``, for convenience.
        quality:     Quality setting actually used.
        in_target_range: Whether *size_bytes* fell within
                         [target_min_kb, target_max_kb] * 1024.
    """

    data: bytes
    size_bytes: int
    quality: int
    in_target_range: bool


class ImageEncoder:
    """Encodes uint8 RGB page arrays to WebP.

    Args:
        quality:       WebP quality, 0-100. Defaults to ``settings.webp_quality``.
        method:        WebP compression effort, 0-6 (6 = slowest/best).
                       Defaults to ``settings.webp_method``.
        target_min_kb: Lower bound of the expected output size range, for
                       logging only. Defaults to ``settings.webp_target_min_kb``.
        target_max_kb: Upper bound of the expected output size range, for
                       logging only. Defaults to ``settings.webp_target_max_kb``.

    Example::

        encoder = ImageEncoder()
        encoded = encoder.encode(final_page)
        redis_client.setex(cache_key, ttl, encoded.data)
    """

    def __init__(
        self,
        quality: int | None = None,
        method: int | None = None,
        target_min_kb: int | None = None,
        target_max_kb: int | None = None,
    ) -> None:
        settings = get_settings()
        self._quality = quality if quality is not None else settings.webp_quality
        self._method = method if method is not None else settings.webp_method
        self._target_min_bytes = (
            target_min_kb if target_min_kb is not None else settings.webp_target_min_kb
        ) * 1024
        self._target_max_bytes = (
            target_max_kb if target_max_kb is not None else settings.webp_target_max_kb
        ) * 1024
        self._log = logger.bind(service="ImageEncoder")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def encode(self, image: NDArray[Any]) -> EncodedImage:
        """Encode *image* as WebP.

        Args:
            image: uint8 RGB ndarray, shape (H, W, 3).

        Returns:
            An :class:`EncodedImage`.

        Raises:
            ValidationError: If *image* is None, not a numpy array, not
                              uint8, or not a 3-channel HxWx3 array.
            ServiceError:    If WebP encoding itself fails unexpectedly.
        """
        self._validate_image(image)

        try:
            pil_image = Image.fromarray(image)
            buffer = io.BytesIO()
            pil_image.save(buffer, format="WEBP", quality=self._quality, method=self._method)
            data = buffer.getvalue()
        except Exception as exc:
            self._log.error(
                "webp_encode_failed",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise ServiceError(
                f"WebP encoding failed: {exc}",
                detail={"error_type": type(exc).__name__},
            ) from exc

        size_bytes = len(data)
        in_target_range = self._target_min_bytes <= size_bytes <= self._target_max_bytes

        if not in_target_range:
            self._log.warning(
                "webp_size_out_of_target_range",
                size_bytes=size_bytes,
                target_min_bytes=self._target_min_bytes,
                target_max_bytes=self._target_max_bytes,
            )
        else:
            self._log.debug("webp_encoded", size_bytes=size_bytes, quality=self._quality)

        return EncodedImage(
            data=data,
            size_bytes=size_bytes,
            quality=self._quality,
            in_target_range=in_target_range,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_image(image: NDArray[Any]) -> None:
        """Validate that *image* is a usable uint8 HxWx3 array.

        Args:
            image: The candidate page ndarray.

        Raises:
            ValidationError: If *image* is None, not a numpy ndarray, not
                              3-dimensional, not 3-channel, or not uint8.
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
        if image.dtype != np.uint8:
            raise ValidationError(
                f"image must be uint8, got {image.dtype}",
                detail={"dtype": str(image.dtype)},
            )
