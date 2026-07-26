"""src/services/video_ingestion.py

Purpose: Abstracted video ingestion interface, with LocalFileStrategy as the
         sole concrete strategy.
PRD: F-1.6
Phase: P2.1

P11.3 note: an APIStreamStrategy (FFmpeg over an HLS .m3u8 manifest) lived
here and was removed along with consumet_client.py and hls_stream_handler.py.
It existed to pull frames from Consumet, an aggregator of pirated anime
streams, which is ruled out for this project. Frames now come from video
files the user holds legitimately, which LocalFileStrategy already covers.
The abstract base class is kept so a lawful remote source can be added later
without reworking callers.
"""

from __future__ import annotations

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
