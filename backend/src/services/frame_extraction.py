"""src/services/frame_extraction.py

Purpose: LocalFrameExtractor — high-level orchestrator that wraps
         LocalFileStrategy and drives frame extraction with memory
         tracking and graceful error handling.
PRD: F-1.6
Phase: P2.2
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import psutil
import structlog

from src.services.video_ingestion import LocalFileStrategy
from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()


@dataclass
class ExtractionStats:
    """Runtime statistics collected during a local frame extraction run.

    Attributes:
        file_path:          Source video file path.
        frames_extracted:   Total frames yielded to the caller.
        frames_skipped:     Frames that were read but not yielded (stride).
        duration_seconds:   Wall-clock time of the extraction pass.
        source_fps:         FPS reported by OpenCV for the source file.
        source_total_frames: Total frame count in the source file.
        peak_memory_mb:     Peak RSS memory during extraction (MB).
        errors:             List of non-fatal error messages encountered.
    """

    file_path: str = ""
    frames_extracted: int = 0
    frames_skipped: int = 0
    duration_seconds: float = 0.0
    source_fps: float = 0.0
    source_total_frames: int = 0
    peak_memory_mb: float = 0.0
    errors: list[str] = field(default_factory=list)

    @property
    def extraction_fps(self) -> float:
        """Effective extraction throughput in frames per second."""
        if self.duration_seconds <= 0:
            return 0.0
        return round(self.frames_extracted / self.duration_seconds, 2)


class LocalFrameExtractor:
    """Extract frames from a local video file.

    This class wraps :class:`~src.services.video_ingestion.LocalFileStrategy`
    and adds:

    - Memory usage tracking via ``psutil``.
    - Structured logging at the start, progress checkpoints, and completion.
    - Aggregation of :class:`ExtractionStats` for the caller.

    Args:
        file_path:           Absolute path to the video file.
        target_fps:          Frames per second to sample. Defaults to 1.
        progress_log_every:  Log a progress message every N frames extracted.
                             Set to 0 to disable. Defaults to 50.

    Example::

        extractor = LocalFrameExtractor("/data/episode01.mp4", target_fps=1)
        for frame_index, frame in extractor.extract():
            batch.append(frame)
        print(extractor.stats)
    """

    def __init__(
        self,
        file_path: str,
        target_fps: int = 1,
        progress_log_every: int = 50,
    ) -> None:
        path = Path(file_path)
        if not path.exists():
            raise ValidationError(f"Video file not found: {file_path}")
        if not path.is_file():
            raise ValidationError(f"Path is not a file: {file_path}")

        self._file_path = str(path)
        self._target_fps = max(1, target_fps)
        self._progress_log_every = progress_log_every
        self._stats = ExtractionStats(file_path=self._file_path)
        self._process = psutil.Process()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract(self) -> Iterator[tuple[int, object]]:
        """Yield (frame_index, BGR ndarray) pairs from the video file.

        Internally uses :class:`LocalFileStrategy` so all resource management
        is handled automatically.

        Yields:
            Tuple of (frame_index, numpy ndarray in BGR colour space).

        Raises:
            ServiceError:   If the underlying video source fails.
            ValidationError: If the file path is invalid.
        """
        log = logger.bind(
            service="LocalFrameExtractor",
            file=self._file_path,
            target_fps=self._target_fps,
        )
        log.info("extraction_started")

        start_time = time.monotonic()
        peak_memory_mb: float = 0.0

        strategy = LocalFileStrategy(self._file_path)

        try:
            for frame_index, frame in strategy.get_frames(target_fps=self._target_fps):
                self._stats.frames_extracted += 1

                # Track peak memory
                try:
                    mem_mb = self._process.memory_info().rss / (1024 * 1024)
                    if mem_mb > peak_memory_mb:
                        peak_memory_mb = mem_mb
                except psutil.Error:
                    pass

                # Progress checkpoint
                if (
                    self._progress_log_every > 0
                    and self._stats.frames_extracted % self._progress_log_every == 0
                ):
                    log.info(
                        "extraction_progress",
                        frames_extracted=self._stats.frames_extracted,
                        memory_mb=round(peak_memory_mb, 1),
                    )

                yield frame_index, frame

        except ServiceError:
            raise
        except Exception as exc:
            msg = f"Unexpected error during extraction: {exc}"
            self._stats.errors.append(msg)
            log.error(
                "extraction_unexpected_error",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise ServiceError(msg) from exc
        finally:
            elapsed = time.monotonic() - start_time
            source_meta = strategy.metadata

            self._stats.duration_seconds = round(elapsed, 3)
            self._stats.source_fps = source_meta.get("fps", 0.0)
            self._stats.source_total_frames = source_meta.get("total_frames", 0)
            self._stats.peak_memory_mb = round(peak_memory_mb, 1)
            # frames_skipped = source frames scanned - frames extracted
            self._stats.frames_skipped = max(
                0,
                self._stats.source_total_frames - self._stats.frames_extracted,
            )

            log.info(
                "extraction_completed",
                frames_extracted=self._stats.frames_extracted,
                frames_skipped=self._stats.frames_skipped,
                duration_seconds=self._stats.duration_seconds,
                extraction_fps=self._stats.extraction_fps,
                peak_memory_mb=self._stats.peak_memory_mb,
                errors=len(self._stats.errors),
            )

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def stats(self) -> ExtractionStats:
        """Return the :class:`ExtractionStats` collected so far.

        Populated progressively during :meth:`extract`; fully populated
        after the generator is exhausted.

        Returns:
            An :class:`ExtractionStats` instance.
        """
        return self._stats

    @property
    def file_path(self) -> str:
        """Absolute path to the source video file.

        Returns:
            The file path string as passed to the constructor.
        """
        return self._file_path
