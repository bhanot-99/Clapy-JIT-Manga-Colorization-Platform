"""src/services/hls_stream_handler.py

Purpose: HLSStreamExtractor — high-level orchestrator for HLS-based frame
         extraction via FFmpeg.  Wraps APIStreamStrategy and adds timeout
         enforcement, memory tracking, and structured logging.
PRD: F-1.6
Phase: P2.3
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import psutil
import structlog

from src.services.video_ingestion import APIStreamStrategy
from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()


@dataclass
class HLSExtractionStats:
    """Runtime statistics for an HLS extraction run.

    Attributes:
        stream_url:        The HLS manifest URL.
        frames_extracted:  Total frames successfully yielded.
        duration_seconds:  Wall-clock time of the extraction pass.
        peak_memory_mb:    Peak RSS memory during extraction (MB).
        ffmpeg_returncode: FFmpeg process exit code (0 = success).
        timed_out:         True if the operation was cut short by the timeout.
        errors:            Non-fatal error messages collected during the run.
    """

    stream_url: str = ""
    frames_extracted: int = 0
    duration_seconds: float = 0.0
    peak_memory_mb: float = 0.0
    ffmpeg_returncode: int | None = None
    timed_out: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def extraction_fps(self) -> float:
        """Effective extraction throughput in frames per second.

        Returns:
            Frames extracted divided by duration, or 0.0 if duration is zero.
        """
        if self.duration_seconds <= 0:
            return 0.0
        return round(self.frames_extracted / self.duration_seconds, 2)


class HLSStreamExtractor:
    """Extract frames from an HLS stream (.m3u8) via FFmpeg.

    This class orchestrates :class:`~src.services.video_ingestion.APIStreamStrategy`
    with additional concerns:

    - A hard wall-clock timeout enforced by the FFmpeg subprocess.
    - Memory monitoring via ``psutil`` throughout the extraction.
    - Structured logging at key lifecycle events.
    - :class:`HLSExtractionStats` accumulation for callers.

    Args:
        stream_url:       Full HLS manifest URL (must start with http/https).
        target_fps:       Frames per second to extract. Defaults to 1.
        timeout_seconds:  Maximum time to allow FFmpeg to run.
                          Defaults to 300 s (5 min).
        progress_log_every: Emit a progress log every N frames. 0 = disabled.

    Raises:
        ValidationError: If *stream_url* is not a valid http/https URL.
        ServiceError:    If FFmpeg is not installed.

    Example::

        extractor = HLSStreamExtractor(
            stream_url="https://cdn.example.com/ep01.m3u8",
            target_fps=1,
            timeout_seconds=180,
        )
        for frame_index, frame in extractor.extract():
            batch.append(frame)
        print(extractor.stats)
    """

    def __init__(
        self,
        stream_url: str,
        target_fps: int = 1,
        timeout_seconds: int = 300,
        progress_log_every: int = 50,
    ) -> None:
        if not stream_url or not stream_url.startswith(("http://", "https://")):
            raise ValidationError(
                f"Invalid HLS stream URL: {stream_url!r}. "
                "Must start with http:// or https://"
            )

        self._stream_url = stream_url
        self._target_fps = max(1, target_fps)
        self._timeout = timeout_seconds
        self._progress_log_every = progress_log_every
        self._stats = HLSExtractionStats(stream_url=stream_url)
        self._process = psutil.Process()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract(self) -> Iterator[tuple[int, object]]:
        """Yield (frame_index, BGR ndarray) pairs extracted from the HLS stream.

        Delegates to :class:`APIStreamStrategy` which:
        1. Calls FFmpeg to download and segment the HLS stream.
        2. Extracts frames at *target_fps* into a temp directory.
        3. Reads and yields them with OpenCV.

        Yields:
            Tuple of (frame_index, numpy ndarray in BGR colour space).

        Raises:
            ServiceError:    If FFmpeg fails, times out, or a read error occurs.
            ValidationError: If the stream URL is invalid.
        """
        log = logger.bind(
            service="HLSStreamExtractor",
            stream_url=self._stream_url,
            target_fps=self._target_fps,
            timeout=self._timeout,
        )
        log.info("hls_extraction_started")

        start_time = time.monotonic()
        peak_memory_mb: float = 0.0

        strategy = APIStreamStrategy(
            stream_url=self._stream_url,
            timeout_seconds=self._timeout,
        )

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

                # Progress log
                if (
                    self._progress_log_every > 0
                    and self._stats.frames_extracted % self._progress_log_every == 0
                ):
                    log.info(
                        "hls_extraction_progress",
                        frames_extracted=self._stats.frames_extracted,
                        memory_mb=round(peak_memory_mb, 1),
                    )

                yield frame_index, frame

        except ServiceError as exc:
            # Detect timeout by checking the error message
            if "timed out" in str(exc).lower():
                self._stats.timed_out = True
            self._stats.errors.append(str(exc))
            raise

        except Exception as exc:
            msg = f"Unexpected error during HLS extraction: {exc}"
            self._stats.errors.append(msg)
            log.error(
                "hls_extraction_unexpected_error",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise ServiceError(msg) from exc

        finally:
            elapsed = time.monotonic() - start_time
            source_meta = strategy.metadata

            self._stats.duration_seconds = round(elapsed, 3)
            self._stats.peak_memory_mb = round(peak_memory_mb, 1)
            self._stats.ffmpeg_returncode = source_meta.get("ffmpeg_returncode")

            log.info(
                "hls_extraction_completed",
                frames_extracted=self._stats.frames_extracted,
                duration_seconds=self._stats.duration_seconds,
                extraction_fps=self._stats.extraction_fps,
                peak_memory_mb=self._stats.peak_memory_mb,
                ffmpeg_returncode=self._stats.ffmpeg_returncode,
                timed_out=self._stats.timed_out,
                errors=len(self._stats.errors),
            )

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def stats(self) -> HLSExtractionStats:
        """Return the :class:`HLSExtractionStats` collected so far.

        Populated progressively during :meth:`extract`; fully populated
        after the generator is exhausted or an error occurs.

        Returns:
            An :class:`HLSExtractionStats` instance.
        """
        return self._stats

    @property
    def stream_url(self) -> str:
        """The HLS manifest URL passed to this extractor.

        Returns:
            The stream URL string.
        """
        return self._stream_url
