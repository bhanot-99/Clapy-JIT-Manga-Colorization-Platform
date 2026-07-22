"""src/services/screentone_filter.py

Purpose: ScreentoneFilter — detects and removes traditional manga
         "screentone" halftone dot patterns before diffusion inference, so
         ControlNet doesn't lock onto the dot texture as if it were line
         art (PRD F-2.6: "High-pass FFT + Gaussian blur to remove Moire
         dot patterns").

         Mechanism: screentone dots are near-periodic high-frequency
         texture, so their energy concentrates away from the DC term in
         the 2-D FFT magnitude spectrum. Detection sums that high-frequency
         energy as a ratio of total spectral energy; if it crosses a
         threshold, the image is treated as screentoned. Removal applies
         an FFT low-pass filter (zeroing the high-frequency band where the
         dot pattern lives, then inverse-transforming) followed by a small
         Gaussian blur to smooth the ringing artifacts the ideal low-pass
         filter leaves behind — the two-step "FFT + Gaussian" defogger.
         Clean (non-screentoned) input is returned unchanged, so line art
         is never needlessly softened.
PRD: F-2.6
Phase: P4.6
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.utils.exceptions import ValidationError

logger = structlog.get_logger()


@dataclass(frozen=True)
class ScreentoneFilterResult:
    """Outcome of running the screentone filter on one image.

    Attributes:
        filtered:           Output image, same shape/dtype as the input.
                            Equal to the input (a copy) when no screentone
                            was detected.
        screentone_detected: Whether the high-frequency energy ratio
                            crossed the detection threshold.
        energy_ratio:        The measured high-frequency energy ratio, for
                            observability/debugging.
    """

    filtered: NDArray[Any]
    screentone_detected: bool
    energy_ratio: float


class ScreentoneFilter:
    """FFT-based screentone (halftone dot) detector and defogger.

    Args:
        high_pass_cutoff_ratio: Fraction of ``min(height, width)`` used as
                                the FFT low-pass radius; frequencies
                                outside it are treated as screentone
                                texture. Defaults to
                                ``settings.screentone_high_pass_cutoff_ratio``.
        gaussian_ksize:         Gaussian blur kernel size (forced odd)
                                applied after the FFT low-pass step.
                                Defaults to ``settings.screentone_gaussian_ksize``.
        detection_threshold:    High-frequency energy ratio above which
                                defogging is applied. Defaults to
                                ``settings.screentone_detection_threshold``.

    Raises:
        ValidationError: If *high_pass_cutoff_ratio* is not in (0, 1), or
                          *gaussian_ksize* < 1.

    Example::

        filt = ScreentoneFilter()
        result = filt.apply(panel_gray)
        if result.screentone_detected:
            panel_gray = result.filtered
    """

    def __init__(
        self,
        high_pass_cutoff_ratio: float | None = None,
        gaussian_ksize: int | None = None,
        detection_threshold: float | None = None,
    ) -> None:
        settings = get_settings()
        cutoff = (
            high_pass_cutoff_ratio
            if high_pass_cutoff_ratio is not None
            else settings.screentone_high_pass_cutoff_ratio
        )
        ksize = gaussian_ksize if gaussian_ksize is not None else settings.screentone_gaussian_ksize
        threshold = (
            detection_threshold
            if detection_threshold is not None
            else settings.screentone_detection_threshold
        )
        if not (0.0 < cutoff < 1.0):
            raise ValidationError(
                f"high_pass_cutoff_ratio must be in (0, 1), got {cutoff}",
                detail={"high_pass_cutoff_ratio": cutoff},
            )
        if ksize < 1:
            raise ValidationError(
                f"gaussian_ksize must be >= 1, got {ksize}",
                detail={"gaussian_ksize": ksize},
            )

        self._cutoff_ratio = cutoff
        self._gaussian_ksize = ksize if ksize % 2 == 1 else ksize + 1
        self._detection_threshold = threshold
        self._log = logger.bind(service="ScreentoneFilter")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def apply(self, image: NDArray[Any]) -> ScreentoneFilterResult:
        """Detect and, if present, remove screentone dot patterns.

        Args:
            image: Grayscale (H, W) or color (H, W, 3) ndarray, any numeric
                   dtype.

        Returns:
            A :class:`ScreentoneFilterResult`.

        Raises:
            ValidationError: If *image* is None, not a numpy array, or has
                              an unsupported number of dimensions.
        """
        self._validate_image(image)

        gray = self._to_grayscale(image)
        energy_ratio = self._high_frequency_energy_ratio(gray)
        detected = energy_ratio >= self._detection_threshold

        if not detected:
            self._log.debug("screentone_not_detected", energy_ratio=round(energy_ratio, 4))
            return ScreentoneFilterResult(
                filtered=image.copy(),
                screentone_detected=False,
                energy_ratio=energy_ratio,
            )

        filtered = self._defog(image)
        self._log.info("screentone_removed", energy_ratio=round(energy_ratio, 4))
        return ScreentoneFilterResult(
            filtered=filtered,
            screentone_detected=True,
            energy_ratio=energy_ratio,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_image(image: NDArray[Any]) -> None:
        """Validate that *image* is a usable 2-D or 3-D array.

        Args:
            image: The candidate image ndarray.

        Raises:
            ValidationError: If *image* is None, not a numpy ndarray, has
                              an unsupported number of dimensions, or is
                              too small to filter (< 8 px on either side).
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
        if image.shape[0] < 8 or image.shape[1] < 8:
            raise ValidationError(
                f"image is too small to filter, got shape {image.shape}",
                detail={"shape": image.shape},
            )

    @staticmethod
    def _to_grayscale(image: NDArray[Any]) -> NDArray[Any]:
        """Convert *image* to a float32 grayscale array for FFT analysis.

        Args:
            image: 2-D or 3-D input array.

        Returns:
            float32 (H, W) array.
        """
        if image.ndim == 2:
            return image.astype(np.float32)
        return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)

    def _low_pass_disk_mask(self, height: int, width: int) -> NDArray[Any]:
        """Build a boolean disk mask marking the FFT "low frequency" region.

        Args:
            height: Image height in pixels.
            width:  Image width in pixels.

        Returns:
            Boolean (H, W) array, True inside the low-pass disk centered
            at the (fftshift-ed) zero-frequency term.
        """
        radius = self._cutoff_ratio * min(height, width) / 2.0
        cy, cx = height / 2.0, width / 2.0
        y_idx, x_idx = np.ogrid[:height, :width]
        dist_sq = (y_idx - cy) ** 2 + (x_idx - cx) ** 2
        result: NDArray[Any] = dist_sq <= radius**2
        return result

    def _high_frequency_energy_ratio(self, gray: NDArray[Any]) -> float:
        """Measure the fraction of spectral energy outside the low-pass disk.

        Args:
            gray: float32 (H, W) grayscale array.

        Returns:
            A ratio in [0.0, 1.0]. Higher means more high-frequency
            (screentone-like) texture.
        """
        spectrum = np.fft.fftshift(np.fft.fft2(gray))
        magnitude = np.abs(spectrum)

        low_pass_mask = self._low_pass_disk_mask(*gray.shape)
        total_energy = float(magnitude.sum()) + 1e-8
        high_energy = float(magnitude[~low_pass_mask].sum())
        return high_energy / total_energy

    def _defog(self, image: NDArray[Any]) -> NDArray[Any]:
        """Apply the FFT low-pass + Gaussian blur defog to *image*.

        Processes each channel independently for color input so hue/tone
        relationships aren't disturbed by the frequency-domain step.

        Args:
            image: Original (H, W) or (H, W, 3) array, any numeric dtype.

        Returns:
            An array of the same shape and dtype as *image*.
        """
        original_dtype = image.dtype
        if image.ndim == 2:
            filtered = self._defog_channel(image.astype(np.float32))
        else:
            channels = [
                self._defog_channel(image[:, :, c].astype(np.float32))
                for c in range(image.shape[2])
            ]
            filtered = np.stack(channels, axis=-1)

        if np.issubdtype(original_dtype, np.integer):
            info = np.iinfo(original_dtype)
            filtered = np.clip(filtered, info.min, info.max)
        return filtered.astype(original_dtype)

    def _defog_channel(self, channel: NDArray[Any]) -> NDArray[Any]:
        """Apply the FFT low-pass + Gaussian blur defog to one 2-D channel.

        Args:
            channel: float32 (H, W) array.

        Returns:
            float32 (H, W) array, low-pass filtered and blurred.
        """
        spectrum = np.fft.fftshift(np.fft.fft2(channel))
        low_pass_mask = self._low_pass_disk_mask(*channel.shape)
        spectrum_filtered = spectrum * low_pass_mask

        reconstructed = np.fft.ifft2(np.fft.ifftshift(spectrum_filtered))
        reconstructed_real: NDArray[Any] = np.real(reconstructed).astype(np.float32)

        blurred: NDArray[Any] = cv2.GaussianBlur(
            reconstructed_real,
            (self._gaussian_ksize, self._gaussian_ksize),
            0,
        )
        return blurred
