"""src/services/frame_sampler.py

Purpose: FrameSamplingCalculator — computes optimal frame sampling parameters
         (stride, target count, estimated batch count) given source video
         properties and caller constraints.
PRD: F-1.6
Phase: P2.4
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import structlog

from src.utils.exceptions import ValidationError

logger = structlog.get_logger()


@dataclass(frozen=True)
class SamplingPlan:
    """Immutable sampling plan produced by :class:`FrameSamplingCalculator`.

    Attributes:
        source_fps:          FPS reported by the video source.
        source_total_frames: Total frame count in the source.
        source_duration_s:   Duration of the source in seconds.
        target_fps:          Desired output frame rate requested by the caller.
        stride:              Every Nth source frame that will be emitted.
        estimated_frames:    Expected number of frames to be yielded.
        batch_size:          Frames per batch (as requested).
        estimated_batches:   Expected number of complete + partial batches.
    """

    source_fps: float
    source_total_frames: int
    source_duration_s: float
    target_fps: int
    stride: int
    estimated_frames: int
    batch_size: int
    estimated_batches: int

    def summary(self) -> str:
        """Return a human-readable one-liner describing the plan.

        Returns:
            A formatted string summarising the key plan parameters.
        """
        return (
            f"SamplingPlan("
            f"source={self.source_total_frames}f@{self.source_fps:.1f}fps "
            f"[{self.source_duration_s:.1f}s] → "
            f"stride={self.stride} → "
            f"~{self.estimated_frames} frames "
            f"in ~{self.estimated_batches} batches of {self.batch_size})"
        )


class FrameSamplingCalculator:
    """Calculate optimal frame-sampling parameters for a video source.

    Given a video's native FPS and total frame count, this class computes:

    - The **stride** (every Nth frame to pick) that achieves *target_fps*.
    - The **estimated frame count** after sampling.
    - The **estimated batch count** for a given batch size.

    All arithmetic is integer-safe; edge cases (zero FPS, very short videos,
    target_fps > source_fps) are handled gracefully.

    Args:
        source_fps:          Frames-per-second of the video source (> 0).
        source_total_frames: Total frames in the source (>= 1).
        batch_size:          Frames per batch used by the collector. Defaults to 100.

    Raises:
        ValidationError: If *source_fps* <= 0 or *source_total_frames* < 1.

    Example::

        calc = FrameSamplingCalculator(
            source_fps=24.0,
            source_total_frames=86400,  # 1-hour video at 24fps
        )
        plan = calc.compute(target_fps=1)
        print(plan.summary())
    """

    def __init__(
        self,
        source_fps: float,
        source_total_frames: int,
        batch_size: int = 100,
    ) -> None:
        if source_fps <= 0:
            raise ValidationError(
                f"source_fps must be > 0, got {source_fps}",
                detail={"source_fps": source_fps},
            )
        if source_total_frames < 1:
            raise ValidationError(
                f"source_total_frames must be >= 1, got {source_total_frames}",
                detail={"source_total_frames": source_total_frames},
            )
        if batch_size < 1:
            raise ValidationError(
                f"batch_size must be >= 1, got {batch_size}",
                detail={"batch_size": batch_size},
            )

        self._source_fps = float(source_fps)
        self._source_total_frames = int(source_total_frames)
        self._batch_size = int(batch_size)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compute(self, target_fps: int = 1) -> SamplingPlan:
        """Compute and return a :class:`SamplingPlan` for *target_fps*.

        Args:
            target_fps: Desired frames per second in the output. Must be >= 1.
                        If *target_fps* > *source_fps*, stride defaults to 1
                        (every frame) and a warning is logged.

        Returns:
            A frozen :class:`SamplingPlan` describing the sampling parameters.

        Raises:
            ValidationError: If *target_fps* < 1.
        """
        if target_fps < 1:
            raise ValidationError(
                f"target_fps must be >= 1, got {target_fps}",
                detail={"target_fps": target_fps},
            )

        # If target exceeds source, warn and emit every frame.
        if target_fps >= self._source_fps:
            logger.warning(
                "sampling_target_exceeds_source",
                target_fps=target_fps,
                source_fps=self._source_fps,
                note="Will emit every frame (stride=1)",
            )
            stride = 1
        else:
            stride = max(1, int(math.floor(self._source_fps / target_fps)))

        estimated_frames = math.ceil(self._source_total_frames / stride)
        estimated_batches = math.ceil(estimated_frames / self._batch_size)
        source_duration_s = self._source_total_frames / self._source_fps

        plan = SamplingPlan(
            source_fps=self._source_fps,
            source_total_frames=self._source_total_frames,
            source_duration_s=round(source_duration_s, 3),
            target_fps=target_fps,
            stride=stride,
            estimated_frames=estimated_frames,
            batch_size=self._batch_size,
            estimated_batches=estimated_batches,
        )

        logger.info(
            "sampling_plan_computed",
            source_fps=self._source_fps,
            source_total_frames=self._source_total_frames,
            target_fps=target_fps,
            stride=stride,
            estimated_frames=estimated_frames,
            estimated_batches=estimated_batches,
            batch_size=self._batch_size,
        )

        return plan

    @classmethod
    def from_metadata(
        cls,
        metadata: dict,
        batch_size: int = 100,
    ) -> FrameSamplingCalculator:
        """Construct a calculator directly from a strategy's metadata dict.

        Args:
            metadata:   Dict returned by ``VideoSourceStrategy.metadata``.
                        Must contain ``fps`` and ``total_frames`` keys.
            batch_size: Frames per batch. Defaults to 100.

        Returns:
            A configured :class:`FrameSamplingCalculator` instance.

        Raises:
            ValidationError: If required keys are missing or invalid.
        """
        try:
            fps = float(metadata["fps"])
            total = int(metadata["total_frames"])
        except KeyError as exc:
            raise ValidationError(
                f"metadata missing required key: {exc}",
                detail={"metadata_keys": list(metadata.keys())},
            ) from exc
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                f"metadata has non-numeric fps/total_frames: {exc}",
                detail={"metadata": metadata},
            ) from exc

        return cls(
            source_fps=fps,
            source_total_frames=total,
            batch_size=batch_size,
        )

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def source_fps(self) -> float:
        """FPS of the video source.

        Returns:
            The source frames-per-second as a float.
        """
        return self._source_fps

    @property
    def source_total_frames(self) -> int:
        """Total frame count of the video source.

        Returns:
            The source total frame count as an int.
        """
        return self._source_total_frames

    @property
    def batch_size(self) -> int:
        """Frames-per-batch setting used in plan computation.

        Returns:
            The batch size as an int.
        """
        return self._batch_size
