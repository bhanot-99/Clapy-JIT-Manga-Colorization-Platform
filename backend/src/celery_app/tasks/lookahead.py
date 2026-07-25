"""src/celery_app/tasks/lookahead.py

Purpose: enqueue_lookahead_chapter — Celery task that pre-colorizes an
         entire upcoming chapter at low priority, per PRD F-3.4 ("On
         chapter open, auto-enqueue next 1-5 chapters at low priority").
         Fans out one ``colorize_page`` (P5.2) dispatch per page in the
         chapter, explicitly routed to the ``low`` queue (30% GPU share,
         Architecture.md §7) regardless of ``colorize_page``'s own default
         queue routing.

         Dispatched by ``src/services/lookahead_engine.py`` (P5.4), which
         owns the "should we trigger, and for which chapters" decision;
         this task only does the actual enqueuing once that decision has
         been made — same task/service split as P3.8's
         ``dispatch_daily_dna_extractions`` (decision + dispatch in one
         Celery task) vs. this phase's split (decision in a plain service,
         dispatch in a Celery task), chosen here because the lookahead
         trigger point is a live request path (chapter open), not a cron.
PRD: F-3.4
Phase: P5.3
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

import structlog
from celery import Task
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.celery_app.tasks.colorization import colorize_page
from src.config.celery import celery_app
from src.config.database import get_async_session, run_isolated
from src.models.celery_jobs import CeleryJob
from src.utils.exceptions import ServiceError

logger = structlog.get_logger()

_TASK_NAME = "src.celery_app.tasks.lookahead.enqueue_lookahead_chapter"
_MAX_RETRIES = 2
_QUEUE_NAME = "low"


@celery_app.task(  # type: ignore[untyped-decorator]  # celery's task decorator ships no type stubs
    bind=True,
    name=_TASK_NAME,
    max_retries=_MAX_RETRIES,
    default_retry_delay=30,
    retry_backoff=True,
    acks_late=True,
)
def enqueue_lookahead_chapter(
    self: Task,
    anime_id: str,
    manga_id: str,
    chapter_id: str,
    chapter: str,
    page_count: int,
) -> dict[str, Any]:
    """Dispatch a low-priority ``colorize_page`` task for every page in one chapter.

    Args:
        anime_id:    UUID string of the anime series (FK to anime_dna).
        manga_id:    MangaDex manga UUID.
        chapter_id:  MangaDex chapter UUID.
        chapter:     Human-readable chapter label (e.g. ``"6"``).
        page_count:  Total number of pages in this chapter.

    Returns:
        A summary dict: ``{"anime_id", "manga_id", "chapter", "dispatched_pages"}``.

    Raises:
        Retry:        Via Celery's own retry mechanism if dispatch fails and
                       attempts remain.
        ServiceError:  If dispatch fails after all retries are exhausted.
    """
    celery_task_id = self.request.id or str(uuid.uuid4())
    attempt = self.request.retries
    started_at = time.monotonic()

    log = logger.bind(
        service="enqueue_lookahead_chapter",
        anime_id=anime_id,
        manga_id=manga_id,
        chapter=chapter,
        celery_task_id=celery_task_id,
        attempt=attempt + 1,
    )
    log.info("lookahead_enqueue_task_started", chapter_id=chapter_id, page_count=page_count)

    try:
        result = run_isolated(
            _run_enqueue(
                celery_task_id=celery_task_id,
                anime_id=anime_id,
                manga_id=manga_id,
                chapter_id=chapter_id,
                chapter=chapter,
                page_count=page_count,
                attempt=attempt,
            )
        )
        log.info(
            "lookahead_enqueue_task_completed",
            dispatched=len(result["dispatched_pages"]),
            duration_seconds=round(time.monotonic() - started_at, 3),
        )
        return result

    except Exception as exc:
        log.error(
            "lookahead_enqueue_task_failed",
            error=str(exc),
            error_type=type(exc).__name__,
            max_retries=self.max_retries,
        )
        run_isolated(_record_attempt_failure(celery_task_id, exc, attempt >= self.max_retries))

        if attempt >= self.max_retries:
            raise ServiceError(
                f"Lookahead enqueue for {manga_id}:ch{chapter} failed after "
                f"{self.max_retries + 1} attempts: {exc}",
                detail={
                    "anime_id": anime_id,
                    "manga_id": manga_id,
                    "celery_task_id": celery_task_id,
                },
            ) from exc
        raise self.retry(exc=exc) from exc


async def _run_enqueue(
    celery_task_id: str,
    anime_id: str,
    manga_id: str,
    chapter_id: str,
    chapter: str,
    page_count: int,
    attempt: int,
) -> dict[str, Any]:
    """Record the attempt and fan out one ``colorize_page`` dispatch per page.

    Args:
        celery_task_id: Celery-assigned task UUID (stable across retries).
        anime_id:        UUID string of the anime series.
        manga_id:        MangaDex manga UUID.
        chapter_id:      MangaDex chapter UUID.
        chapter:         Human-readable chapter label.
        page_count:      Total number of pages in this chapter.
        attempt:         Zero-based retry count for this task instance.

    Returns:
        A summary dict: ``{"anime_id", "manga_id", "chapter", "dispatched_pages"}``.
    """
    args = {
        "anime_id": anime_id,
        "manga_id": manga_id,
        "chapter_id": chapter_id,
        "chapter": chapter,
        "page_count": page_count,
    }
    session_factory = get_async_session()

    async with session_factory() as session:
        job_id = await _upsert_job_started(session, celery_task_id, args, attempt)
        await session.commit()

    dispatched_pages: list[str] = []
    for page_index in range(page_count):
        page_label = str(page_index + 1)
        colorize_page.apply_async(
            kwargs={
                "anime_id": anime_id,
                "manga_id": manga_id,
                "chapter_id": chapter_id,
                "chapter": chapter,
                "page": page_label,
                "page_index": page_index,
            },
            queue=_QUEUE_NAME,
        )
        dispatched_pages.append(page_label)

    async with session_factory() as session:
        await _mark_job_success(session, job_id, dispatched_pages)
        await session.commit()

    return {
        "anime_id": anime_id,
        "manga_id": manga_id,
        "chapter": chapter,
        "dispatched_pages": dispatched_pages,
    }


async def _record_attempt_failure(celery_task_id: str, exc: Exception, is_final: bool) -> None:
    """Best-effort update of the celery_jobs row after a failed attempt.

    Args:
        celery_task_id: Celery-assigned task UUID.
        exc:             The exception that caused this attempt to fail.
        is_final:        Whether this was the last allowed attempt.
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
            await session.commit()
    except Exception:  # noqa: BLE001 — this is a best-effort audit write
        logger.warning("celery_job_failure_record_failed", celery_task_id=celery_task_id)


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
        args:            Task arguments to snapshot into args_json.
        retry_count:     Zero-based retry count for this attempt.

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
        priority=5,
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
    dispatched_pages: list[str],
) -> None:
    """Update the celery_jobs row with the successful outcome.

    Args:
        session:          Active async DB session.
        job_id:            UUID primary key of the celery_jobs row.
        dispatched_pages:  Page labels successfully dispatched.
    """
    job = await session.get(CeleryJob, job_id)
    if job is None:
        return

    now = datetime.now(timezone.utc)
    job.status = "success"
    job.finished_at = now
    if job.started_at is not None:
        job.duration_s = (now - job.started_at).total_seconds()
    job.result_json = {"dispatched_pages": dispatched_pages}
