"""src/services/frame_preprocessor.py

Purpose: FramePreprocessor — converts raw BGR OpenCV frames into normalised
         float32 RGB tensors ready for the ML inference pipeline.

         Processing steps (in order):
           1. BGR → RGB colour channel swap.
           2. Resize to target resolution (default 512×512) using INTER_AREA
              (best quality for downscaling manga-style images).
           3. Normalise pixel values from uint8 [0, 255] to float32 [0.0, 1.0].

PRD: F-1.7
Phase: P2.6
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import structlog

from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()

# Default output resolution required by SDXL + ControlNet pipelines.
_DEFAULT_WIDTH: int = 512
_DEFAULT_HEIGHT: int = 512


@dataclass(frozen=True)
class PreprocessedFrame:
    """Container for a single preprocessed frame.

    Attributes:
        frame_index:    Original index from the video source.
        rgb_float32:    Numpy ndarray of shape (H, W, 3), dtype float32,
                        values in [0.0, 1.0], channel order RGB.
        original_shape: (H, W, C) shape of the frame before resizing.
        target_shape:   (H, W, C) shape after resizing.
    """

    frame_index: int
    rgb_float32: np.ndarray
    original_shape: tuple[int, ...]
    target_shape: tuple[int, ...]


class FramePreprocessor:
    """Preprocess raw BGR frames into float32 RGB tensors.

    Applies the three-step normalisation pipeline (BGR→RGB, resize,
    normalise) to each frame yielded by an upstream extractor.

    Args:
        target_width:  Output width in pixels. Defaults to 512.
        target_height: Output height in pixels. Defaults to 512.
        interpolation: OpenCV interpolation flag used when resizing.
                       Defaults to ``cv2.INTER_AREA`` (best for downscaling).

    Raises:
        ValidationError: If *target_width* or *target_height* is < 1.

    Example::

        preprocessor = FramePreprocessor()
        extractor = LocalFrameExtractor("/data/ep01.mp4")

        for frame_index, raw_frame in extractor.extract():
            result = preprocessor.process(frame_index, raw_frame)
            model_input = result.rgb_float32          # shape: (512, 512, 3)
    """

    def __init__(
        self,
        target_width: int = _DEFAULT_WIDTH,
        target_height: int = _DEFAULT_HEIGHT,
        interpolation: int = cv2.INTER_AREA,
    ) -> None:
        if target_width < 1:
            raise ValidationError(
                f"target_width must be >= 1, got {target_width}",
                detail={"target_width": target_width},
            )
        if target_height < 1:
            raise ValidationError(
                f"target_height must be >= 1, got {target_height}",
                detail={"target_height": target_height},
            )

        self._target_width = target_width
        self._target_height = target_height
        self._interpolation = interpolation

        logger.debug(
            "frame_preprocessor_init",
            target_width=target_width,
            target_height=target_height,
            interpolation=interpolation,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def process(self, frame_index: int, bgr_frame: np.ndarray) -> PreprocessedFrame:
        """Preprocess a single BGR frame.

        Steps:
          1. Validate the input array.
          2. BGR → RGB channel swap.
          3. Resize to ``(target_height, target_width)`` via ``interpolation``.
          4. Cast to float32 and normalise to [0.0, 1.0].

        Args:
            frame_index: Original frame index from the video source.
            bgr_frame:   OpenCV BGR ndarray (uint8, shape H×W×3).

        Returns:
            A :class:`PreprocessedFrame` containing the processed tensor.

        Raises:
            ValidationError: If *bgr_frame* is None, wrong shape, or wrong dtype.
            ServiceError:    If an unexpected error occurs during processing.
        """
        self._validate_frame(frame_index, bgr_frame)

        try:
            original_shape = bgr_frame.shape

            # Step 1 — BGR → RGB
            rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)

            # Step 2 — Resize
            if rgb.shape[1] != self._target_width or rgb.shape[0] != self._target_height:
                rgb = cv2.resize(
                    rgb,
                    (self._target_width, self._target_height),
                    interpolation=self._interpolation,
                )

            # Step 3 — Normalise to float32 [0, 1]
            rgb_float32: np.ndarray = rgb.astype(np.float32) / 255.0

            target_shape = rgb_float32.shape

            logger.debug(
                "frame_preprocessed",
                frame_index=frame_index,
                original_shape=original_shape,
                target_shape=target_shape,
            )

            return PreprocessedFrame(
                frame_index=frame_index,
                rgb_float32=rgb_float32,
                original_shape=original_shape,
                target_shape=target_shape,
            )

        except (ValidationError, ServiceError):
            raise
        except Exception as exc:
            logger.error(
                "frame_preprocess_failed",
                frame_index=frame_index,
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise ServiceError(
                f"FramePreprocessor failed on frame {frame_index}: {exc}",
                detail={"frame_index": frame_index},
            ) from exc

    def process_batch(
        self,
        frames: list[tuple[int, np.ndarray]],
    ) -> list[PreprocessedFrame]:
        """Preprocess a list of (frame_index, bgr_frame) pairs.

        Args:
            frames: List of ``(frame_index, bgr_ndarray)`` tuples.

        Returns:
            List of :class:`PreprocessedFrame` objects in the same order.

        Raises:
            ValidationError: If any frame fails validation.
            ServiceError:    If processing fails for any frame.
        """
        log = logger.bind(
            service="FramePreprocessor",
            batch_size=len(frames),
        )
        log.info("batch_preprocess_started")
        results: list[PreprocessedFrame] = []
        for frame_index, bgr_frame in frames:
            results.append(self.process(frame_index, bgr_frame))
        log.info("batch_preprocess_completed", count=len(results))
        return results

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def target_size(self) -> tuple[int, int]:
        """Target output size as (width, height).

        Returns:
            Tuple of (target_width, target_height).
        """
        return (self._target_width, self._target_height)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_frame(frame_index: int, bgr_frame: np.ndarray) -> None:
        """Validate that *bgr_frame* is a usable OpenCV frame.

        Args:
            frame_index: Used in error messages for context.
            bgr_frame:   The frame ndarray to validate.

        Raises:
            ValidationError: If the frame is None, not a numpy array,
                             not 3-dimensional, or has a channel count != 3.
        """
        if bgr_frame is None:
            raise ValidationError(
                f"Frame {frame_index} is None",
                detail={"frame_index": frame_index},
            )
        if not isinstance(bgr_frame, np.ndarray):
            raise ValidationError(
                f"Frame {frame_index} must be a numpy ndarray, "
                f"got {type(bgr_frame).__name__}",
                detail={"frame_index": frame_index, "type": type(bgr_frame).__name__},
            )
        if bgr_frame.ndim != 3:
            raise ValidationError(
                f"Frame {frame_index} must have 3 dimensions (H, W, C), "
                f"got {bgr_frame.ndim}",
                detail={"frame_index": frame_index, "shape": bgr_frame.shape},
            )
        if bgr_frame.shape[2] != 3:
            raise ValidationError(
                f"Frame {frame_index} must have 3 channels, "
                f"got {bgr_frame.shape[2]}",
                detail={"frame_index": frame_index, "channels": bgr_frame.shape[2]},
            )
