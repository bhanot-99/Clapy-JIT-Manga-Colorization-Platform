"""src/services/stream_metadata_logger.py

Purpose: P2.10 — Structured metadata logger for video extraction runs.

Collects, validates, and emits a single structured log event summarising
every key metric of a completed extraction pass:

  - Source identity (file path, source type).
  - Timing   (wall-clock duration, effective extraction FPS).
  - Frames   (extracted count, skipped count, target FPS, stride).
  - Resources (peak RSS memory in MB).
  - Batches  (count written, total bytes on disk).
  - Errors   (count + first error message for quick triage).

Also writes an optional JSON sidecar file so the metrics are queryable
outside the log stream (useful for dashboards and post-mortems).

PRD: F-1.6
Phase: P2.10
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import structlog

from src.utils.exceptions import ServiceError

logger = structlog.get_logger()


@dataclass
class ExtractionMetadata:
    """All metrics from a single video extraction run.

    Fields are split into logical groups for clarity.

    Attributes:
        run_id:              Caller-supplied identifier (e.g. task ID or UUID).
        source_type:         ``"local_file"``. (``"hls_stream"`` was the only
                             other value; its producer was removed in P11.3.)
        source_path:         File path of the ingested video.

        source_fps:          Native FPS of the video source.
        source_total_frames: Total frames in the source.
        source_duration_s:   Duration of the source in seconds.

        target_fps:          Requested extraction FPS.
        stride:              Every Nth source frame that was emitted.

        frames_extracted:    Frames successfully yielded.
        frames_skipped:      Source frames not yielded (due to stride).

        peak_memory_mb:      Peak RSS during extraction (MB).
        wall_duration_s:     Wall-clock time from start to finish.
        extraction_fps:      Throughput: frames_extracted / wall_duration_s.

        batches_written:     Number of batch files on disk.
        total_batch_bytes:   Combined on-disk size of all batch files.

        error_count:         Number of non-fatal errors encountered.
        first_error:         First error message, or empty string.

        recorded_at:         Unix timestamp when this record was created.
    """

    run_id: str = ""
    source_type: str = ""
    source_path: str = ""

    source_fps: float = 0.0
    source_total_frames: int = 0
    source_duration_s: float = 0.0

    target_fps: int = 1
    stride: int = 1

    frames_extracted: int = 0
    frames_skipped: int = 0

    peak_memory_mb: float = 0.0
    wall_duration_s: float = 0.0
    extraction_fps: float = 0.0

    batches_written: int = 0
    total_batch_bytes: int = 0

    error_count: int = 0
    first_error: str = ""

    recorded_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        """Serialise to a plain dict (JSON-safe values only).

        Returns:
            Dict representation of this metadata record.
        """
        return asdict(self)


class StreamMetadataLogger:
    """Collect and emit structured metadata for one extraction run.

    Designed to be used after (or during) an extraction pass.  Call
    :meth:`record` with an :class:`ExtractionMetadata` instance to:

    1. Emit a single structured ``structlog`` event at INFO level.
    2. Optionally write a JSON sidecar file alongside the batch directory.

    Args:
        sidecar_dir:  If set, writes ``<run_id>_metadata.json`` here.
                      Directory is created automatically.  Set to None to
                      skip sidecar writing.

    Example::

        meta = ExtractionMetadata(
            run_id="task-001",
            source_type="local_file",
            source_path="/data/ep01.mp4",
            source_fps=24.0,
            source_total_frames=1440,
            source_duration_s=60.0,
            target_fps=1,
            stride=24,
            frames_extracted=60,
            frames_skipped=1380,
            peak_memory_mb=145.3,
            wall_duration_s=4.2,
            extraction_fps=14.3,
            batches_written=1,
            total_batch_bytes=204800,
        )

        sml = StreamMetadataLogger(sidecar_dir="/data/batches/ep01")
        sml.record(meta)
    """

    def __init__(self, sidecar_dir: str | None = None) -> None:
        self._sidecar_dir = Path(sidecar_dir) if sidecar_dir else None

        if self._sidecar_dir is not None:
            try:
                self._sidecar_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise ServiceError(
                    f"Cannot create sidecar directory: {self._sidecar_dir}",
                    detail={"error": str(exc)},
                ) from exc

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def record(self, meta: ExtractionMetadata) -> str | None:
        """Emit structured log event and optionally write the JSON sidecar.

        Args:
            meta: Populated :class:`ExtractionMetadata` instance.

        Returns:
            Absolute path to the JSON sidecar file if written, else ``None``.

        Raises:
            ServiceError: If sidecar writing fails.
        """
        self._emit_log(meta)
        sidecar_path = self._write_sidecar(meta) if self._sidecar_dir else None
        return str(sidecar_path) if sidecar_path else None

    @staticmethod
    def from_extraction_stats(
        run_id: str,
        source_type: str,
        extraction_stats: object,
        batch_summary: object | None = None,
        sampling_plan: object | None = None,
    ) -> ExtractionMetadata:
        """Build an :class:`ExtractionMetadata` from P2 dataclass instances.

        Accepts the stats/summary/plan objects produced by the P2 services
        and assembles them into a single metadata record.

        Args:
            run_id:          Caller-supplied identifier string.
            source_type:     ``"local_file"``.
            extraction_stats: :class:`~src.services.frame_extraction.ExtractionStats`.
            batch_summary:   Optional :class:`~src.services.batch_collector.CollectionSummary`.
            sampling_plan:   Optional :class:`~src.services.frame_sampler.SamplingPlan`.

        Returns:
            A fully populated :class:`ExtractionMetadata` instance.
        """
        # Read defensively via getattr: callers pass the stats object
        # positionally as `object`, so absent fields fall back to defaults.
        frames_extracted: int = getattr(extraction_stats, "frames_extracted", 0)
        frames_skipped: int = getattr(extraction_stats, "frames_skipped", 0)
        peak_memory_mb: float = getattr(extraction_stats, "peak_memory_mb", 0.0)
        wall_duration_s: float = getattr(extraction_stats, "duration_seconds", 0.0)
        errors: list = getattr(extraction_stats, "errors", [])

        source_fps: float = getattr(extraction_stats, "source_fps", 0.0)
        source_total_frames: int = getattr(extraction_stats, "source_total_frames", 0)

        # The removed HLS extractor stored stream_url here instead; with only
        # LocalFileStrategy left, file_path is the sole source (P11.3).
        source_path: str = getattr(extraction_stats, "file_path", "") or ""

        # Throughput
        extraction_fps = (
            round(frames_extracted / wall_duration_s, 2)
            if wall_duration_s > 0
            else 0.0
        )
        source_duration_s = (
            source_total_frames / source_fps
            if source_fps > 0
            else 0.0
        )

        # Batch stats
        batches_written: int = getattr(batch_summary, "total_batches", 0)
        total_batch_bytes: int = getattr(batch_summary, "total_size_bytes", 0)

        # Sampling plan
        target_fps: int = getattr(sampling_plan, "target_fps", 1)
        stride: int = getattr(sampling_plan, "stride", 1)

        return ExtractionMetadata(
            run_id=run_id,
            source_type=source_type,
            source_path=source_path,
            source_fps=source_fps,
            source_total_frames=source_total_frames,
            source_duration_s=round(source_duration_s, 3),
            target_fps=target_fps,
            stride=stride,
            frames_extracted=frames_extracted,
            frames_skipped=frames_skipped,
            peak_memory_mb=peak_memory_mb,
            wall_duration_s=wall_duration_s,
            extraction_fps=extraction_fps,
            batches_written=batches_written,
            total_batch_bytes=total_batch_bytes,
            error_count=len(errors),
            first_error=str(errors[0]) if errors else "",
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _emit_log(meta: ExtractionMetadata) -> None:
        """Emit the structured log event.

        Args:
            meta: The metadata to log.
        """
        logger.info(
            "extraction_run_complete",
            run_id=meta.run_id,
            source_type=meta.source_type,
            source_path=meta.source_path,
            source_fps=meta.source_fps,
            source_duration_s=meta.source_duration_s,
            source_total_frames=meta.source_total_frames,
            target_fps=meta.target_fps,
            stride=meta.stride,
            frames_extracted=meta.frames_extracted,
            frames_skipped=meta.frames_skipped,
            peak_memory_mb=meta.peak_memory_mb,
            wall_duration_s=meta.wall_duration_s,
            extraction_fps=meta.extraction_fps,
            batches_written=meta.batches_written,
            total_batch_bytes=meta.total_batch_bytes,
            error_count=meta.error_count,
            first_error=meta.first_error or None,
            recorded_at=meta.recorded_at,
        )

    def _write_sidecar(self, meta: ExtractionMetadata) -> Path:
        """Write the metadata as a JSON sidecar file.

        File is named ``<run_id>_metadata.json`` and placed in
        ``self._sidecar_dir``.  Existing files are overwritten.

        Args:
            meta: The metadata to serialise.

        Returns:
            Path to the written file.

        Raises:
            ServiceError: If the write fails.
        """
        # Sanitise run_id for use as a filename component.
        safe_id = "".join(
            c if (c.isalnum() or c in "-_") else "_"
            for c in (meta.run_id or "unknown")
        )
        filename = f"{safe_id}_metadata.json"
        sidecar_path = self._sidecar_dir / filename  # type: ignore[operator]

        try:
            with open(sidecar_path, "w", encoding="utf-8") as fh:
                json.dump(meta.to_dict(), fh, indent=2)
            logger.debug(
                "sidecar_written",
                path=str(sidecar_path),
                run_id=meta.run_id,
            )
        except OSError as exc:
            raise ServiceError(
                f"Failed to write metadata sidecar: {sidecar_path}",
                detail={"error": str(exc)},
            ) from exc

        return sidecar_path
