"""src/services/video_ingestion.py

Purpose: Abstracted video ingestion interface with concrete strategies for
         local files and HLS API streams.
PRD: F-1.6
Phase: P2.1
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Iterator
from pathlib import Path

import cv2
import structlog

from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()


class VideoSourceStrategy(ABC):
    """Abstract base class for all video ingestion sources.

    Implementations must yield (frame_index, frame_matrix) tuples and
    provide a ``close()`` method that releases all held resources.

    Usage::

        strategy = LocalFileStrategy("/path/to/episode.mp4")
        try:
            for frame_index, frame in strategy.get_frames(target_fps=1):
                process(frame)
        finally:
            strategy.close()
    """

    @abstractmethod
    def get_frames(self, target_fps: int = 1) -> Iterator[tuple[int, object]]:
        """Yield (frame_index, BGR frame ndarray) tuples at *target_fps*.

        Args:
            target_fps: Desired output frame rate.  At 1 FPS one frame per
                        second of source video is emitted.  At 0 every frame
                        is emitted.

        Yields:
            Tuple of (frame_index, numpy ndarray in BGR format).

        Raises:
            ServiceError: If the source cannot be opened or read.
        """

    @abstractmethod
    def close(self) -> None:
        """Release all resources held by this strategy.

        Must be idempotent (safe to call multiple times).
        """

    @property
    @abstractmethod
    def metadata(self) -> dict:
        """Return a dict of source metadata after the first ``get_frames`` call.

        Keys: ``fps``, ``total_frames``, ``duration_seconds``, ``source``.
        """


class LocalFileStrategy(VideoSourceStrategy):
    """Read frames from a local video file using OpenCV.

    Args:
        file_path: Absolute path to the video file.

    Raises:
        ValidationError: If *file_path* does not exist or is not a file.
    """

    def __init__(self, file_path: str) -> None:
        path = Path(file_path)
        if not path.exists():
            raise ValidationError(f"Video file not found: {file_path}")
        if not path.is_file():
            raise ValidationError(f"Path is not a file: {file_path}")

        self._file_path = str(path)
        self._cap: cv2.VideoCapture | None = None
        self._fps: float = 0.0
        self._total_frames: int = 0
        self._duration_seconds: float = 0.0
        self._opened: bool = False

    def get_frames(self, target_fps: int = 1) -> Iterator[tuple[int, object]]:
        """Yield frames from the local file at *target_fps*.

        Args:
            target_fps: Target frames per second to sample.  Use 0 for every frame.

        Yields:
            (frame_index, BGR ndarray) tuples.

        Raises:
            ServiceError: If the file cannot be opened or a read error occurs.
        """
        log = logger.bind(strategy="LocalFileStrategy", file=self._file_path)

        try:
            self._cap = cv2.VideoCapture(self._file_path)
            if not self._cap.isOpened():
                raise ServiceError(
                    f"Cannot open video file: {self._file_path}",
                    detail={"file_path": self._file_path},
                )

            self._fps = self._cap.get(cv2.CAP_PROP_FPS) or 24.0
            self._total_frames = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
            self._duration_seconds = (
                self._total_frames / self._fps if self._fps > 0 else 0.0
            )
            self._opened = True

            stride = max(1, int(self._fps / target_fps)) if target_fps > 0 else 1

            log.info(
                "local_file_strategy_opened",
                fps=self._fps,
                total_frames=self._total_frames,
                duration_seconds=round(self._duration_seconds, 2),
                stride=stride,
                target_fps=target_fps,
            )

            frame_index = 0
            emitted = 0
            while True:
                ret, frame = self._cap.read()
                if not ret:
                    break

                if frame_index % stride == 0:
                    log.debug("frame_extracted", frame_index=frame_index)
                    emitted += 1
                    yield frame_index, frame

                frame_index += 1

            log.info(
                "local_file_strategy_completed",
                frames_scanned=frame_index,
                frames_emitted=emitted,
            )

        except ServiceError:
            raise
        except Exception as exc:
            log.error(
                "local_file_strategy_error",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise ServiceError(f"LocalFileStrategy failed: {exc}") from exc
        finally:
            self.close()

    def close(self) -> None:
        """Release the OpenCV VideoCapture.  Safe to call multiple times."""
        if self._cap is not None:
            self._cap.release()
            self._cap = None
            if self._opened:
                logger.info("local_file_strategy_closed", file=self._file_path)

    @property
    def metadata(self) -> dict:
        """Return source metadata.

        Returns:
            Dict with fps, total_frames, duration_seconds, source keys.
        """
        return {
            "fps": self._fps,
            "total_frames": self._total_frames,
            "duration_seconds": self._duration_seconds,
            "source": "local_file",
            "file_path": self._file_path,
        }


class APIStreamStrategy(VideoSourceStrategy):
    """Extract frames from an HLS stream URL by piping through FFmpeg.

    FFmpeg reads the HLS manifest (.m3u8) and writes raw frames to a temp
    directory which OpenCV then reads.  The temp directory is cleaned up in
    ``close()``.

    Args:
        stream_url:       HLS manifest URL (.m3u8).
        timeout_seconds:  Maximum wall-clock time for the FFmpeg subprocess.
                          Defaults to 300 s (5 min).

    Raises:
        ValidationError: If *stream_url* is empty or does not look like a URL.
        ServiceError:    If FFmpeg is not installed or the stream fails.
    """

    _FFMPEG_TIMEOUT_DEFAULT: int = 300  # seconds

    def __init__(
        self,
        stream_url: str,
        timeout_seconds: int = _FFMPEG_TIMEOUT_DEFAULT,
    ) -> None:
        if not stream_url or not stream_url.startswith(("http://", "https://")):
            raise ValidationError(
                f"Invalid stream URL: {stream_url!r}. Must start with http:// or https://"
            )

        self._stream_url = stream_url
        self._timeout = timeout_seconds
        self._tmp_dir: tempfile.TemporaryDirectory | None = None  # type: ignore[type-arg]
        self._fps: float = 0.0
        self._total_frames: int = 0
        self._duration_seconds: float = 0.0
        self._proc_returncode: int | None = None
        self._opened: bool = False

        # Verify ffmpeg is available at construction time so failures are fast.
        self._check_ffmpeg()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _check_ffmpeg() -> None:
        """Raise ServiceError if ffmpeg is not found on PATH."""
        try:
            result = subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True,
                timeout=5,
                check=False,
            )
            if result.returncode != 0:
                raise ServiceError("ffmpeg returned non-zero on -version check")
        except FileNotFoundError as exc:
            raise ServiceError(
                "ffmpeg not found on PATH. Install it with: sudo apt install ffmpeg"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise ServiceError("ffmpeg -version timed out (5 s)") from exc

    def _extract_with_ffmpeg(self, output_pattern: str, target_fps: int) -> None:
        """Run FFmpeg to extract frames from the HLS stream.

        Args:
            output_pattern: printf-style path pattern for output frames,
                            e.g. '/tmp/abc/frame_%06d.jpg'.
            target_fps:     Frames per second to extract.

        Raises:
            ServiceError: If FFmpeg exits with a non-zero return code or times out.
        """
        log = logger.bind(strategy="APIStreamStrategy", url=self._stream_url)

        cmd = [
            "ffmpeg",
            "-i", self._stream_url,
            "-vf", f"fps={max(target_fps, 1)}",
            "-qscale:v", "2",        # High-quality JPEG
            "-threads", "2",          # Limit CPU to avoid starvation
            output_pattern,
            "-y",                     # Overwrite without asking
        ]

        log.info(
            "ffmpeg_extraction_started",
            cmd=" ".join(cmd),
            timeout=self._timeout,
            target_fps=target_fps,
        )

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=self._timeout,
                check=False,
            )
            self._proc_returncode = proc.returncode
            if proc.returncode != 0:
                stderr_tail = (proc.stderr or b"")[-500:].decode("utf-8", errors="replace")
                raise ServiceError(
                    f"ffmpeg exited with code {proc.returncode}",
                    detail={"stderr": stderr_tail, "url": self._stream_url},
                )
            log.info("ffmpeg_extraction_completed", returncode=proc.returncode)

        except subprocess.TimeoutExpired as exc:
            raise ServiceError(
                f"ffmpeg timed out after {self._timeout} s for URL: {self._stream_url}",
                detail={"timeout": self._timeout},
            ) from exc

    def get_frames(self, target_fps: int = 1) -> Iterator[tuple[int, object]]:
        """Extract and yield frames from the HLS stream.

        Frames are extracted to a temp directory via FFmpeg, then read and
        yielded sequentially with OpenCV.

        Args:
            target_fps: Desired output frame rate for extraction.

        Yields:
            (frame_index, BGR ndarray) tuples, sorted by filename.

        Raises:
            ServiceError: If FFmpeg fails or frame reading errors occur.
        """
        log = logger.bind(strategy="APIStreamStrategy", url=self._stream_url)

        try:
            self._tmp_dir = tempfile.TemporaryDirectory(prefix="np_hls_")
            output_pattern = os.path.join(self._tmp_dir.name, "frame_%06d.jpg")

            self._extract_with_ffmpeg(output_pattern, target_fps)

            # Collect extracted frames
            frame_files = sorted(
                Path(self._tmp_dir.name).glob("frame_*.jpg"),
                key=lambda p: p.name,
            )
            self._total_frames = len(frame_files)
            self._fps = float(target_fps)
            self._duration_seconds = (
                self._total_frames / self._fps if self._fps > 0 else 0.0
            )
            self._opened = True

            log.info(
                "api_stream_strategy_frames_ready",
                frame_count=self._total_frames,
                tmp_dir=self._tmp_dir.name,
            )

            emitted = 0
            for frame_index, frame_path in enumerate(frame_files):
                frame = cv2.imread(str(frame_path))
                if frame is None:
                    log.warning("frame_read_failed", path=str(frame_path))
                    continue
                log.debug("frame_yielded", frame_index=frame_index, path=frame_path.name)
                emitted += 1
                yield frame_index, frame

            log.info(
                "api_stream_strategy_completed",
                frames_emitted=emitted,
                frames_total=self._total_frames,
            )

        except ServiceError:
            raise
        except Exception as exc:
            log.error(
                "api_stream_strategy_error",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise ServiceError(f"APIStreamStrategy failed: {exc}") from exc
        finally:
            self.close()

    def close(self) -> None:
        """Clean up the temporary frame directory.  Safe to call multiple times."""
        if self._tmp_dir is not None:
            try:
                self._tmp_dir.cleanup()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "api_stream_strategy_cleanup_failed",
                    error=str(exc),
                    tmp_dir=getattr(self._tmp_dir, "name", "unknown"),
                )
            self._tmp_dir = None
            if self._opened:
                logger.info("api_stream_strategy_closed", url=self._stream_url)

    @property
    def metadata(self) -> dict:
        """Return stream metadata.

        Returns:
            Dict with fps, total_frames, duration_seconds, source keys.
        """
        return {
            "fps": self._fps,
            "total_frames": self._total_frames,
            "duration_seconds": self._duration_seconds,
            "source": "api_stream",
            "stream_url": self._stream_url,
            "ffmpeg_returncode": self._proc_returncode,
        }
