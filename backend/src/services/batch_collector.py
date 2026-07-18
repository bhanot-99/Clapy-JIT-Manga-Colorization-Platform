"""src/services/batch_collector.py

Purpose: BatchCollector — accumulates frames into fixed-size batches and
         persists each batch to disk as a gzip-compressed pickle file.
         Provides a manifest, cleanup, and reload utilities.
PRD: F-1.6
Phase: P2.5
"""

from __future__ import annotations

import gzip
import json
import pickle
import shutil
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

import structlog

from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()


@dataclass
class BatchManifest:
    """Metadata record written alongside each batch file.

    Attributes:
        batch_index:     Zero-based batch number.
        frame_count:     Number of frames in this batch.
        file_path:       Absolute path to the .pkl.gz file.
        size_bytes:      On-disk size of the .pkl.gz file.
        created_at:      Unix timestamp when the batch was persisted.
        source_fps:      FPS of the originating video source.
        frame_indices:   List of original frame indices in this batch.
    """

    batch_index: int
    frame_count: int
    file_path: str
    size_bytes: int
    created_at: float
    source_fps: float
    frame_indices: list[int]


@dataclass
class CollectionSummary:
    """Summary produced at the end of a collection run.

    Attributes:
        output_dir:         Directory where batches were written.
        total_frames:       Total frames collected across all batches.
        total_batches:      Number of batch files created.
        total_size_bytes:   Combined on-disk size of all batch files.
        duration_seconds:   Wall-clock time for the entire collection run.
        batch_size:         Configured frames-per-batch.
        manifest_path:      Path to the JSON manifest file.
        errors:             Non-fatal errors encountered.
    """

    output_dir: str = ""
    total_frames: int = 0
    total_batches: int = 0
    total_size_bytes: int = 0
    duration_seconds: float = 0.0
    batch_size: int = 0
    manifest_path: str = ""
    errors: list[str] = field(default_factory=list)


class BatchCollector:
    """Accumulate frames into fixed-size batches and persist them to disk.

    Each batch is serialised as a gzip-compressed pickle file containing a
    list of ``(frame_index, ndarray)`` tuples.  A JSON manifest is written
    to ``<output_dir>/manifest.json`` when :meth:`finalise` is called (or
    when the context manager exits).

    Args:
        output_dir:  Directory to write batch files and the manifest.
                     Created automatically if it does not exist.
        batch_size:  Number of frames per batch file. Defaults to 100.
        source_fps:  FPS of the originating video source (metadata only).

    Raises:
        ValidationError: If *batch_size* < 1.
        ServiceError:    If *output_dir* cannot be created.

    Example (iterator)::

        collector = BatchCollector("/data/batches/ep01", batch_size=100)
        extractor = LocalFrameExtractor("/data/ep01.mp4")
        for batch_path in collector.collect(extractor.extract()):
            print(f"Saved batch: {batch_path}")
        summary = collector.finalise()
        print(summary)

    Example (manual)::

        with BatchCollector("/data/batches/ep01") as collector:
            for frame_index, frame in extractor.extract():
                collector.add(frame_index, frame)
    """

    _BATCH_FILENAME_TEMPLATE = "batch_{index:04d}.pkl.gz"
    _MANIFEST_FILENAME = "manifest.json"

    def __init__(
        self,
        output_dir: str,
        batch_size: int = 100,
        source_fps: float = 0.0,
    ) -> None:
        if batch_size < 1:
            raise ValidationError(
                f"batch_size must be >= 1, got {batch_size}",
                detail={"batch_size": batch_size},
            )

        self._output_dir = Path(output_dir)
        self._batch_size = int(batch_size)
        self._source_fps = float(source_fps)

        self._buffer: list[tuple[int, object]] = []
        self._batch_index: int = 0
        self._manifests: list[BatchManifest] = []
        self._total_frames: int = 0
        self._total_size_bytes: int = 0
        self._errors: list[str] = []
        self._start_time: float = time.monotonic()
        self._finalised: bool = False

        self._ensure_output_dir()

    # ------------------------------------------------------------------
    # Context manager support
    # ------------------------------------------------------------------

    def __enter__(self) -> BatchCollector:
        """Enter the context manager.

        Returns:
            self
        """
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Flush and finalise on context exit.

        Args:
            exc_type: Exception type, if any.
            exc_val:  Exception value, if any.
            exc_tb:   Exception traceback, if any.
        """
        if not self._finalised:
            self.finalise()
        return None  # Don't suppress exceptions

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def collect(
        self,
        frame_stream: Iterator[tuple[int, object]],
    ) -> Iterator[str]:
        """Drive frame collection from a generator and flush batches automatically.

        Yields the path of each batch file as it is written to disk.

        Args:
            frame_stream: An iterator yielding ``(frame_index, ndarray)`` pairs,
                          e.g. from :meth:`~LocalFrameExtractor.extract`.

        Yields:
            Absolute path string of each persisted batch file.

        Raises:
            ServiceError: If a batch cannot be written to disk.
        """
        log = logger.bind(
            service="BatchCollector",
            output_dir=str(self._output_dir),
            batch_size=self._batch_size,
        )
        log.info("collection_started")

        for frame_index, frame in frame_stream:
            self._buffer.append((frame_index, frame))

            if len(self._buffer) >= self._batch_size:
                batch_path = self._flush_buffer()
                yield batch_path

        # Flush any remaining frames as a partial batch
        if self._buffer:
            batch_path = self._flush_buffer()
            yield batch_path

    def add(self, frame_index: int, frame: object) -> str | None:
        """Add a single frame to the internal buffer.

        Automatically flushes when the buffer reaches *batch_size*.

        Args:
            frame_index: Original source frame index.
            frame:       BGR ndarray to store.

        Returns:
            The path of the persisted batch file if a flush occurred,
            ``None`` otherwise.

        Raises:
            ServiceError: If the batch flush fails.
        """
        self._buffer.append((frame_index, frame))
        if len(self._buffer) >= self._batch_size:
            return self._flush_buffer()
        return None

    def finalise(self) -> CollectionSummary:
        """Flush any remaining frames and write the manifest JSON.

        Should be called once after all frames have been added.  The context
        manager calls this automatically on exit.

        Returns:
            A :class:`CollectionSummary` describing the entire collection run.

        Raises:
            ServiceError: If the manifest cannot be written.
        """
        if self._finalised:
            logger.warning("batch_collector_already_finalised")
            return self._build_summary()

        if self._buffer:
            self._flush_buffer()

        manifest_path = self._write_manifest()
        self._finalised = True

        summary = self._build_summary(manifest_path=str(manifest_path))

        logger.info(
            "collection_finalised",
            total_frames=summary.total_frames,
            total_batches=summary.total_batches,
            total_size_bytes=summary.total_size_bytes,
            duration_seconds=summary.duration_seconds,
            manifest_path=summary.manifest_path,
            errors=len(summary.errors),
        )

        return summary

    def cleanup(self) -> None:
        """Delete the entire output directory and all batch files.

        Useful in tests or after failed extractions.  Safe to call even if
        the directory does not exist.

        Raises:
            ServiceError: If the directory cannot be removed.
        """
        try:
            if self._output_dir.exists():
                shutil.rmtree(self._output_dir)
                logger.info(
                    "batch_collector_cleaned_up",
                    output_dir=str(self._output_dir),
                )
        except OSError as exc:
            raise ServiceError(
                f"Failed to remove batch directory: {self._output_dir}",
                detail={"error": str(exc)},
            ) from exc

    @staticmethod
    def load_batch(batch_path: str) -> list[tuple[int, object]]:
        """Load a persisted batch file back into memory.

        Args:
            batch_path: Absolute or relative path to a ``*.pkl.gz`` batch file.

        Returns:
            List of ``(frame_index, ndarray)`` tuples in the order they were stored.

        Raises:
            ServiceError: If the file does not exist or cannot be deserialised.
        """
        path = Path(batch_path)
        if not path.exists():
            raise ServiceError(
                f"Batch file not found: {batch_path}",
                detail={"batch_path": batch_path},
            )

        try:
            with gzip.open(path, "rb") as fh:
                data: list[tuple[int, object]] = pickle.load(fh)  # noqa: S301
            logger.debug("batch_loaded", path=batch_path, frame_count=len(data))
            return data
        except (pickle.UnpicklingError, EOFError, OSError) as exc:
            raise ServiceError(
                f"Failed to load batch file: {batch_path}",
                detail={"error": str(exc)},
            ) from exc

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def output_dir(self) -> str:
        """Absolute path to the output directory.

        Returns:
            The output directory path as a string.
        """
        return str(self._output_dir)

    @property
    def batches_written(self) -> int:
        """Number of batch files written so far.

        Returns:
            Count of persisted batches.
        """
        return self._batch_index

    @property
    def total_frames_collected(self) -> int:
        """Total frames added to the collector so far (including buffered).

        Returns:
            Total frame count.
        """
        return self._total_frames + len(self._buffer)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _ensure_output_dir(self) -> None:
        """Create output directory if it does not exist.

        Raises:
            ServiceError: If directory creation fails.
        """
        try:
            self._output_dir.mkdir(parents=True, exist_ok=True)
            logger.debug(
                "batch_collector_output_dir_ready",
                output_dir=str(self._output_dir),
            )
        except OSError as exc:
            raise ServiceError(
                f"Cannot create output directory: {self._output_dir}",
                detail={"error": str(exc)},
            ) from exc

    def _flush_buffer(self) -> str:
        """Serialise the current buffer to a gzip-compressed pickle file.

        Resets the internal buffer after a successful write.

        Returns:
            Absolute path of the written batch file.

        Raises:
            ServiceError: If writing fails.
        """
        if not self._buffer:
            raise ServiceError("Cannot flush an empty buffer.")

        filename = self._BATCH_FILENAME_TEMPLATE.format(index=self._batch_index)
        batch_path = self._output_dir / filename
        frame_indices = [fi for fi, _ in self._buffer]
        frame_count = len(self._buffer)

        try:
            with gzip.open(batch_path, "wb") as fh:
                pickle.dump(self._buffer, fh, protocol=pickle.HIGHEST_PROTOCOL)
            size_bytes = batch_path.stat().st_size
        except OSError as exc:
            raise ServiceError(
                f"Failed to write batch file: {batch_path}",
                detail={"error": str(exc), "batch_index": self._batch_index},
            ) from exc

        manifest = BatchManifest(
            batch_index=self._batch_index,
            frame_count=frame_count,
            file_path=str(batch_path),
            size_bytes=size_bytes,
            created_at=time.time(),
            source_fps=self._source_fps,
            frame_indices=frame_indices,
        )
        self._manifests.append(manifest)
        self._total_frames += frame_count
        self._total_size_bytes += size_bytes
        self._batch_index += 1

        logger.info(
            "batch_flushed",
            batch_index=manifest.batch_index,
            frame_count=frame_count,
            size_bytes=size_bytes,
            path=str(batch_path),
        )

        self._buffer = []
        return str(batch_path)

    def _write_manifest(self) -> Path:
        """Serialise ``self._manifests`` to a JSON file.

        Returns:
            :class:`Path` to the written manifest file.

        Raises:
            ServiceError: If the JSON file cannot be written.
        """
        manifest_path = self._output_dir / self._MANIFEST_FILENAME
        payload = {
            "output_dir": str(self._output_dir),
            "batch_size": self._batch_size,
            "total_batches": len(self._manifests),
            "total_frames": self._total_frames,
            "total_size_bytes": self._total_size_bytes,
            "source_fps": self._source_fps,
            "batches": [asdict(m) for m in self._manifests],
        }

        try:
            with open(manifest_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            logger.debug(
                "manifest_written",
                path=str(manifest_path),
                total_batches=len(self._manifests),
            )
        except OSError as exc:
            raise ServiceError(
                f"Failed to write manifest: {manifest_path}",
                detail={"error": str(exc)},
            ) from exc

        return manifest_path

    def _build_summary(self, manifest_path: str = "") -> CollectionSummary:
        """Build a :class:`CollectionSummary` from current state.

        Args:
            manifest_path: Optional path to the manifest file.

        Returns:
            A :class:`CollectionSummary` instance.
        """
        return CollectionSummary(
            output_dir=str(self._output_dir),
            total_frames=self._total_frames,
            total_batches=self._batch_index,
            total_size_bytes=self._total_size_bytes,
            duration_seconds=round(time.monotonic() - self._start_time, 3),
            batch_size=self._batch_size,
            manifest_path=manifest_path,
            errors=list(self._errors),
        )
