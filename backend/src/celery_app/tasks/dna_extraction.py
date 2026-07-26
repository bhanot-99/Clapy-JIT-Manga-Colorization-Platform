"""src/celery_app/tasks/dna_extraction.py

Purpose: extract_dna_batch — Celery task that runs the full offline Visual
         DNA extraction pipeline for one anime series. Loads previously
         collected frame batches from disk (a BatchCollector manifest),
         clusters their dominant colors via DNAExtractor, validates and
         serializes the result, writes style_vector.json, and persists a
         new versioned row to the anime_dna table. Every attempt is
         recorded in celery_jobs (rules.md A12) and every successful or
         terminally-failed run writes an audit_logs row (rules.md A2 /
         PRD F-1.5).

         Also defines dispatch_daily_dna_extractions — the periodic task
         registered on celery beat (src/celery_app/beat_schedule.py) that
         queues extract_dna_batch for up to settings.dna_extraction_daily_quota
         anime series per day whose manifest is ready but DNA is not.
PRD: F-1.12
Phase: P3.8, P3.9, P3.10
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

import structlog
from celery import Task
from celery.utils.log import get_task_logger
from numpy.typing import NDArray
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.celery import celery_app
from src.config.database import get_async_session, run_isolated
from src.config.settings import get_settings
from src.models.anime_dna import AnimeDNA
from src.models.anime_metadata import AnimeMetadata
from src.models.audit_logs import AuditLog
from src.models.celery_jobs import CeleryJob
from src.services.batch_collector import BatchCollector
from src.services.dna_extractor import DNAExtractor
from src.services.dna_persistence import DNAPersistence
from src.services.dna_serializer import DNAMetadata, DNASerializer
from src.utils.exceptions import DNAExtractionError

logger = structlog.get_logger()
task_logger = get_task_logger(__name__)

_TASK_NAME = "src.celery_app.tasks.dna_extraction.extract_dna_batch"
_DISPATCH_TASK_NAME = "src.celery_app.tasks.dna_extraction.dispatch_daily_dna_extractions"
_QUEUE_NAME = "extraction"
_MAX_RETRIES = 3
_MANIFEST_FILENAME = "manifest.json"


@celery_app.task(  # type: ignore[untyped-decorator]  # celery's task decorator ships no type stubs
    bind=True,
    name=_TASK_NAME,
    max_retries=_MAX_RETRIES,
    default_retry_delay=300,
    retry_backoff=True,
    retry_backoff_max=3600,
    retry_jitter=True,
    acks_late=True,
)
def extract_dna_batch(
    self: Task,
    anime_id: str,
    manifest_path: str,
    n_clusters: int | None = None,
    style_vector_dir: str | None = None,
) -> dict[str, Any]:
    """Extract and persist Visual DNA for one anime series.

    Reads the batch file list from the ``BatchCollector`` manifest at
    *manifest_path*, streams every batch through ``DNAExtractor``,
    serializes the result to ``style_vector.json``, and persists a new
    ``anime_dna`` row. A ``celery_jobs`` row is created on the first
    attempt and updated in place on every retry and on the final outcome.

    Args:
        anime_id:         UUID string of the anime series (FK to anime_metadata.id).
        manifest_path:     Path to the BatchCollector JSON manifest listing
                            frame batch files to process.
        n_clusters:        Requested dominant-color cluster count. Defaults to
                            ``settings.dna_n_clusters`` when not given.
        style_vector_dir:  Directory to write style_vector.json into. Defaults
                            to the manifest file's own directory.

    Returns:
        A summary dict: ``{"dna_id", "version", "n_clusters", "total_frames",
        "style_vector_path"}``.

    Raises:
        Retry:              Via Celery's own retry mechanism if extraction
                             fails and attempts remain.
        DNAExtractionError:  If extraction fails after all retries are
                             exhausted.
    """
    celery_task_id = self.request.id or str(uuid.uuid4())
    attempt = self.request.retries
    started_at = time.monotonic()
    if n_clusters is None:
        n_clusters = get_settings().dna_n_clusters

    log = logger.bind(
        service="extract_dna_batch",
        anime_id=anime_id,
        celery_task_id=celery_task_id,
        attempt=attempt + 1,
    )
    log.info("dna_extraction_task_started", manifest_path=manifest_path, n_clusters=n_clusters)

    try:
        result = run_isolated(
            _run_extraction(
                celery_task_id=celery_task_id,
                anime_id=anime_id,
                manifest_path=manifest_path,
                n_clusters=n_clusters,
                style_vector_dir=style_vector_dir,
                attempt=attempt,
            )
        )
        log.info(
            "dna_extraction_task_completed",
            dna_id=result["dna_id"],
            duration_seconds=round(time.monotonic() - started_at, 3),
        )
        return result

    except Exception as exc:
        log.error(
            "dna_extraction_task_failed",
            error=str(exc),
            error_type=type(exc).__name__,
            max_retries=self.max_retries,
        )
        run_isolated(
            _record_attempt_failure(
                celery_task_id, anime_id, exc, is_final=attempt >= self.max_retries
            )
        )

        if attempt >= self.max_retries:
            raise DNAExtractionError(
                f"DNA extraction for anime {anime_id} failed after "
                f"{self.max_retries + 1} attempts: {exc}",
                detail={"anime_id": anime_id, "celery_task_id": celery_task_id},
            ) from exc
        raise self.retry(exc=exc) from exc


async def _run_extraction(
    celery_task_id: str,
    anime_id: str,
    manifest_path: str,
    n_clusters: int,
    style_vector_dir: str | None,
    attempt: int,
) -> dict[str, Any]:
    """Run one extraction attempt end-to-end inside an event loop.

    Args:
        celery_task_id:    Celery-assigned task UUID (stable across retries).
        anime_id:          UUID string of the anime series.
        manifest_path:     Path to the BatchCollector JSON manifest.
        n_clusters:        Requested cluster count.
        style_vector_dir:  Output directory override for style_vector.json.
        attempt:           Zero-based retry count for this task instance.

    Returns:
        A summary dict describing the persisted DNA record.

    Raises:
        DNAExtractionError: If the manifest is missing/empty or clustering fails.
        DatabaseError:       If persistence fails.
    """
    args = {"anime_id": anime_id, "manifest_path": manifest_path, "n_clusters": n_clusters}
    session_factory = get_async_session()

    async with session_factory() as session:
        job_id = await _upsert_job_started(session, celery_task_id, args, attempt)
        await session.commit()

    batch_paths = _load_batch_paths(manifest_path)
    extractor = DNAExtractor(anime_id=anime_id, n_clusters=n_clusters)
    extraction_result = extractor.extract(_iter_batches(batch_paths))

    metadata = DNASerializer.serialize(extraction_result)
    output_dir = style_vector_dir or str(Path(manifest_path).resolve().parent)
    style_vector_path = DNASerializer.write_to_file(
        metadata, str(Path(output_dir) / "style_vector.json")
    )

    async with session_factory() as session:
        record = await DNAPersistence.save(
            db=session,
            anime_id=uuid.UUID(anime_id),
            metadata=metadata,
            style_vector_path=style_vector_path,
        )
        await _mark_job_success(session, job_id, metadata, record)
        await session.execute(
            update(AnimeMetadata)
            .where(AnimeMetadata.id == uuid.UUID(anime_id))
            .values(dna_ready=True)
        )
        session.add(
            AuditLog(
                event_type="dna.extracted",
                actor_id="celery:dna_extraction",
                entity_id=str(record.id),
                entity_type="anime_dna",
                payload={
                    "anime_id": anime_id,
                    "version": record.version,
                    "n_clusters": record.cluster_count,
                    "total_frames": record.frame_count,
                    "celery_task_id": celery_task_id,
                },
            )
        )
        await session.commit()

    return {
        "dna_id": str(record.id),
        "version": record.version,
        "n_clusters": record.cluster_count,
        "total_frames": record.frame_count,
        "style_vector_path": style_vector_path,
    }


async def _record_attempt_failure(
    celery_task_id: str, anime_id: str, exc: Exception, is_final: bool
) -> None:
    """Best-effort update of the celery_jobs row after a failed attempt.

    Writes an ``audit_logs`` row on the final (non-retryable) failure only —
    intermediate retries are already visible via the ``celery_jobs`` row's
    ``retry_count``, so logging every attempt as an audit event would just
    be noise.

    Args:
        celery_task_id: Celery-assigned task UUID.
        anime_id:       UUID string of the anime series being extracted.
        exc:            The exception that caused this attempt to fail.
        is_final:       Whether this was the last allowed attempt.

    Note:
        Failures here are logged but never raised — losing the ability to
        record job status must not mask the original extraction error.
    """
    try:
        session_factory = get_async_session()
        async with session_factory() as session:
            stmt = select(CeleryJob).where(CeleryJob.celery_task_id == celery_task_id)
            job = (await session.execute(stmt)).scalar_one_or_none()
            if job is None:
                return
            job.status = "failed" if is_final else "started"
            job.error_msg = str(exc)[:2000]
            if is_final:
                job.finished_at = datetime.now(timezone.utc)
                session.add(
                    AuditLog(
                        event_type="dna.extraction_failed",
                        actor_id="celery:dna_extraction",
                        entity_id=anime_id,
                        entity_type="anime",
                        payload={
                            "error": str(exc)[:500],
                            "error_type": type(exc).__name__,
                            "celery_task_id": celery_task_id,
                        },
                    )
                )
            await session.commit()
    except Exception:  # noqa: BLE001 — this is a best-effort audit write
        logger.warning(
            "celery_job_failure_record_failed",
            celery_task_id=celery_task_id,
        )


async def _upsert_job_started(
    session: AsyncSession,
    celery_task_id: str,
    args: dict[str, Any],
    retry_count: int,
) -> uuid.UUID:
    """Create or update the celery_jobs row marking this attempt as started.

    Args:
        session:        Active async DB session.
        celery_task_id: Celery-assigned task UUID (stable across retries).
        args:           Task arguments to snapshot into args_json.
        retry_count:    Zero-based retry count for this attempt.

    Returns:
        The UUID primary key of the celery_jobs row.
    """
    stmt = select(CeleryJob).where(CeleryJob.celery_task_id == celery_task_id)
    job = (await session.execute(stmt)).scalar_one_or_none()

    if job is not None:
        job.status = "started"
        job.retry_count = retry_count
        job.started_at = datetime.now(timezone.utc)
        await session.flush()
        return job.id

    job = CeleryJob(
        celery_task_id=celery_task_id,
        task_name=_TASK_NAME,
        queue=_QUEUE_NAME,
        status="started",
        priority=1,
        args_json=args,
        retry_count=retry_count,
        max_retries=_MAX_RETRIES,
        started_at=datetime.now(timezone.utc),
    )
    session.add(job)
    await session.flush()
    await session.refresh(job)
    return job.id


async def _mark_job_success(
    session: AsyncSession,
    job_id: uuid.UUID,
    metadata: DNAMetadata,
    record: AnimeDNA,
) -> None:
    """Update the celery_jobs row with the successful outcome.

    Args:
        session:  Active async DB session.
        job_id:   UUID primary key of the celery_jobs row.
        metadata: The serialized DNA metadata produced this run.
        record:   The persisted AnimeDNA row.
    """
    job = await session.get(CeleryJob, job_id)
    if job is None:
        return

    now = datetime.now(timezone.utc)
    job.status = "success"
    job.finished_at = now
    if job.started_at is not None:
        job.duration_s = (now - job.started_at).total_seconds()
    job.result_json = {
        "dna_id": str(record.id),
        "version": record.version,
        "n_clusters": metadata.n_clusters,
        "total_frames": metadata.total_frames,
    }


def _load_batch_paths(manifest_path: str) -> list[str]:
    """Read a BatchCollector manifest and return its ordered batch file paths.

    Args:
        manifest_path: Path to the manifest JSON file.

    Returns:
        Batch file paths, ordered by ``batch_index``.

    Raises:
        DNAExtractionError: If the manifest is missing, unreadable, or lists
                             no batches.
    """
    manifest_file = Path(manifest_path)
    if not manifest_file.is_file():
        raise DNAExtractionError(
            f"Manifest not found: {manifest_path}",
            detail={"manifest_path": manifest_path},
        )

    try:
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DNAExtractionError(
            f"Failed to read manifest: {manifest_path}: {exc}",
            detail={"manifest_path": manifest_path},
        ) from exc

    batches = data.get("batches", [])
    if not batches:
        raise DNAExtractionError(
            f"Manifest at {manifest_path} lists no batches",
            detail={"manifest_path": manifest_path},
        )

    ordered = sorted(batches, key=lambda b: b["batch_index"])
    return [b["file_path"] for b in ordered]


def _iter_batches(batch_paths: list[str]) -> Iterator[list[tuple[int, NDArray[Any]]]]:
    """Lazily load each batch file in order.

    Args:
        batch_paths: Ordered list of ``*.pkl.gz`` batch file paths.

    Yields:
        One decoded ``(frame_index, ndarray)`` list per batch file.
    """
    for path in batch_paths:
        yield cast("list[tuple[int, NDArray[Any]]]", BatchCollector.load_batch(path))


@celery_app.task(name=_DISPATCH_TASK_NAME)  # type: ignore[untyped-decorator]
def dispatch_daily_dna_extractions() -> dict[str, Any]:
    """Queue ``extract_dna_batch`` for anime series pending DNA extraction.

    Registered on celery beat (``src/celery_app/beat_schedule.py``) to run
    once daily, off-peak. Selects up to ``settings.dna_extraction_daily_quota``
    ``anime_metadata`` rows with ``dna_ready=False``, oldest first, and
    dispatches one ``extract_dna_batch`` task per anime whose manifest
    (``<dna_manifest_dir>/<anime_id>/manifest.json``) already exists.
    Candidates without a manifest yet are skipped and picked up on a later run.

    Returns:
        A summary dict: ``{"dispatched": [anime_id, ...], "skipped":
        [anime_id, ...], "quota": int}``.
    """
    return run_isolated(_dispatch_pending_extractions())


async def _dispatch_pending_extractions() -> dict[str, Any]:
    """Find pending anime series and dispatch extraction for the ready ones.

    Returns:
        A summary dict: ``{"dispatched": [...], "skipped": [...], "quota": int}``.
    """
    settings = get_settings()
    quota = settings.dna_extraction_daily_quota
    session_factory = get_async_session()

    async with session_factory() as session:
        stmt = (
            select(AnimeMetadata)
            .where(AnimeMetadata.dna_ready.is_(False))
            .order_by(AnimeMetadata.created_at)
            .limit(quota)
        )
        candidates = (await session.execute(stmt)).scalars().all()

    dispatched: list[str] = []
    skipped: list[str] = []

    for anime in candidates:
        anime_id = str(anime.id)
        manifest_path = Path(settings.dna_manifest_dir) / anime_id / _MANIFEST_FILENAME

        if not manifest_path.is_file():
            skipped.append(anime_id)
            logger.warning(
                "dna_extraction_manifest_missing",
                anime_id=anime_id,
                manifest_path=str(manifest_path),
            )
            continue

        extract_dna_batch.delay(anime_id=anime_id, manifest_path=str(manifest_path))
        dispatched.append(anime_id)

    logger.info(
        "dna_extraction_daily_dispatch_completed",
        dispatched=len(dispatched),
        skipped=len(skipped),
        quota=quota,
    )
    return {"dispatched": dispatched, "skipped": skipped, "quota": quota}
