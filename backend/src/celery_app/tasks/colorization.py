"""src/celery_app/tasks/colorization.py

Purpose: colorize_page — the Celery task that colorizes one B&W manga page
         end-to-end (PRD F-3.1/F-2.*), wiring together every Phase 4
         building block for real:

           MangaDexClient (fetch B&W bytes)
             -> decode to ndarray
             -> AnimeDNA lookup (DNAPersistence.get_latest + style_vector.json)
             -> InferencePipeline (PanelDetector -> TextProtector ->
                ScreentoneFilter -> ConditioningMerger -> DiffusionInference
                -> PageAssembler)
             -> ImageEncoder (WebP)
             -> Redis SETEX (interim direct write — see note below)
             -> celery_jobs row (A12) + audit_logs row (F-1.5, via
                inference_audit.log_inference_result)

         Every Phase 4 service already existed as an isolated, tested unit;
         this task is the first place they are wired together against a
         real (or MockTransport-faked, in tests) MangaDex fetch and a real
         DB-backed DNA lookup, mirroring how ``dna_extraction.py`` (P3.8)
         wired DNAExtractor+DNASerializer+DNAPersistence together.

         Redis note: the colorized WebP is written directly via a
         short-lived ``redis.asyncio.Redis.from_url(...)`` client using the
         ``color:{manga_id}:{chapter}:{page}`` key pattern already
         documented as a placeholder in ``src/config/redis.py``, TTL'd at
         ``settings.color_cache_ttl_seconds``. This intentionally does NOT
         go through ``src/config/redis.py``'s ``get_redis_pool()`` — that
         pool is only initialized by the FastAPI lifespan
         (``init_redis()``), which never runs in a Celery worker process.
         A dedicated ``src/services/cache_manager.py`` (Phase 5.7) is
         expected to formalize this into a reusable, key-pattern-owning
         service — same "pulled forward, to be formalized later" precedent
         as P3.8's Celery app / P3.9's ``dna_manifest_dir`` convention.
PRD: F-3.1, F-2.1
Phase: P5.2
"""

from __future__ import annotations

import asyncio
import io
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import redis.asyncio as aioredis
import structlog
from celery import Task
from numpy.typing import NDArray
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.celery import celery_app
from src.config.database import get_async_session
from src.config.settings import get_settings
from src.models.audit_logs import AuditLog
from src.models.celery_jobs import CeleryJob
from src.services.conditioning import ConditioningMerger
from src.services.diffusion_inference import DiffusionInference
from src.services.dna_persistence import DNAPersistence
from src.services.dna_serializer import DNAMetadata
from src.services.image_encoder import EncodedImage, ImageEncoder
from src.services.inference_audit import log_inference_result
from src.services.inference_pipeline import InferenceContext, InferencePipeline, PanelState
from src.services.mangadex_client import MangaDexClient
from src.services.page_assembly import PageAssembler
from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()

_TASK_NAME = "src.celery_app.tasks.colorization.colorize_page"
_MAX_RETRIES = 3
_DEFAULT_QUEUE = "high"


@celery_app.task(  # type: ignore[untyped-decorator]  # celery's task decorator ships no type stubs
    bind=True,
    name=_TASK_NAME,
    max_retries=_MAX_RETRIES,
    default_retry_delay=10,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    acks_late=True,
)
def colorize_page(
    self: Task,
    anime_id: str,
    manga_id: str,
    chapter_id: str,
    chapter: str,
    page: str,
    page_index: int,
) -> dict[str, Any]:
    """Colorize one B&W manga page and cache the result.

    Args:
        anime_id:    UUID string of the anime series (FK to anime_dna) whose
                     Visual DNA drives the color palette/LoRA.
        manga_id:    MangaDex manga UUID — the B&W source and cache-key subject.
        chapter_id:  MangaDex chapter UUID, used to resolve the @Home CDN node.
        chapter:     Human-readable chapter label (e.g. ``"5"``), used for
                     the cache key and audit/logging context.
        page:        Human-readable page label (e.g. ``"1"``), used for the
                     cache key and audit/logging context.
        page_index:  0-based page index within the chapter, used to fetch
                     the correct page from MangaDex.

    Returns:
        A summary dict: ``{"size_bytes", "in_target_range", "panel_count",
        "fallback_panels", "cache_key"}``.

    Raises:
        Retry:        Via Celery's own retry mechanism if colorization fails
                       and attempts remain.
        ServiceError:  If colorization fails after all retries are exhausted.
    """
    celery_task_id = self.request.id or str(uuid.uuid4())
    attempt = self.request.retries
    started_at = time.monotonic()

    log = logger.bind(
        service="colorize_page",
        anime_id=anime_id,
        manga_id=manga_id,
        chapter=chapter,
        page=page,
        celery_task_id=celery_task_id,
        attempt=attempt + 1,
    )
    log.info("colorize_page_task_started", chapter_id=chapter_id, page_index=page_index)

    try:
        result = asyncio.run(
            _run_colorization(
                celery_task_id=celery_task_id,
                anime_id=anime_id,
                manga_id=manga_id,
                chapter_id=chapter_id,
                chapter=chapter,
                page=page,
                page_index=page_index,
                attempt=attempt,
            )
        )
        log.info(
            "colorize_page_task_completed",
            size_bytes=result["size_bytes"],
            duration_seconds=round(time.monotonic() - started_at, 3),
        )
        return result

    except Exception as exc:
        log.error(
            "colorize_page_task_failed",
            error=str(exc),
            error_type=type(exc).__name__,
            max_retries=self.max_retries,
        )
        asyncio.run(
            _record_attempt_failure(
                celery_task_id, anime_id, manga_id, chapter, page, exc, attempt >= self.max_retries
            )
        )

        if attempt >= self.max_retries:
            raise ServiceError(
                f"Colorization of {manga_id}:ch{chapter}:p{page} failed after "
                f"{self.max_retries + 1} attempts: {exc}",
                detail={
                    "anime_id": anime_id,
                    "manga_id": manga_id,
                    "celery_task_id": celery_task_id,
                },
            ) from exc
        raise self.retry(exc=exc) from exc


async def _run_colorization(
    celery_task_id: str,
    anime_id: str,
    manga_id: str,
    chapter_id: str,
    chapter: str,
    page: str,
    page_index: int,
    attempt: int,
) -> dict[str, Any]:
    """Run one colorization attempt end-to-end inside an event loop.

    Args:
        celery_task_id: Celery-assigned task UUID (stable across retries).
        anime_id:        UUID string of the anime series.
        manga_id:        MangaDex manga UUID.
        chapter_id:      MangaDex chapter UUID.
        chapter:         Human-readable chapter label.
        page:            Human-readable page label.
        page_index:      0-based page index within the chapter.
        attempt:         Zero-based retry count for this task instance.

    Returns:
        A summary dict describing the cached, encoded result.

    Raises:
        ValidationError: If no Visual DNA exists yet for *anime_id*.
        ServiceError:     If the pipeline fails to complete.
    """
    args = {
        "anime_id": anime_id,
        "manga_id": manga_id,
        "chapter_id": chapter_id,
        "chapter": chapter,
        "page": page,
        "page_index": page_index,
    }
    session_factory = get_async_session()

    async with session_factory() as session:
        job_id = await _upsert_job_started(session, celery_task_id, args, attempt)
        style_vector, lora_path = await _load_dna(session, anime_id)
        await session.commit()

    page_image = await _fetch_page_image(chapter_id, page_index)

    context = InferenceContext(
        anime_id=anime_id,
        chapter=chapter,
        page=page,
        page_image=page_image,
        style_vector=style_vector,
        lora_path=lora_path,
    )
    pipeline = _build_pipeline()
    pipeline.run(context)
    assert context.final_page is not None  # guaranteed once run() reaches COMPLETED

    encoded = ImageEncoder().encode(context.final_page)
    cache_key = f"color:{manga_id}:{chapter}:{page}"
    await _cache_result(cache_key, encoded)

    fallback_panels = sum(1 for panel in context.panels if panel.fallback_used)

    async with session_factory() as session:
        await _mark_job_success(session, job_id, encoded, fallback_panels)
        await log_inference_result(session, context, celery_task_id=celery_task_id)
        await session.commit()

    return {
        "size_bytes": encoded.size_bytes,
        "in_target_range": encoded.in_target_range,
        "panel_count": len(context.panels),
        "fallback_panels": fallback_panels,
        "cache_key": cache_key,
    }


def _build_pipeline() -> InferencePipeline:
    """Construct a real, fully-wired :class:`InferencePipeline`.

    Returns:
        An :class:`InferencePipeline` with ``diffusion_fn`` adapted from a
        fresh :class:`DiffusionInference` and ``post_process_fn`` from a
        fresh :class:`PageAssembler` — the concrete wiring
        ``inference_pipeline.py`` (P4.3) was built to accept.
    """
    diffusion = DiffusionInference()

    def diffusion_fn(panel_state: PanelState, context: InferenceContext) -> NDArray[Any]:
        assert panel_state.conditioning is not None  # set by the CONDITIONING stage
        result = diffusion.colorize_panel(
            context.anime_id,
            context.chapter,
            context.page,
            panel_state.panel.panel_index,
            panel_state.conditioning,
        )
        return result.image

    return InferencePipeline(
        conditioner=ConditioningMerger(),
        diffusion_fn=diffusion_fn,
        post_process_fn=PageAssembler().assemble,
    )


async def _fetch_page_image(chapter_id: str, page_index: int) -> NDArray[Any]:
    """Fetch one B&W page from MangaDex and decode it to an RGB ndarray.

    Args:
        chapter_id: MangaDex chapter UUID.
        page_index: 0-based page index within the chapter.

    Returns:
        uint8 RGB ndarray, shape (H, W, 3).

    Raises:
        ExternalAPIError: If the MangaDex fetch fails.
        ServiceError:      If the fetched bytes cannot be decoded as an image.
    """
    async with MangaDexClient() as client:
        fetched = await client.fetch_page(chapter_id=chapter_id, page_index=page_index)

    try:
        image = Image.open(io.BytesIO(fetched.content)).convert("RGB")
        return np.array(image)
    except Exception as exc:
        raise ServiceError(
            f"Failed to decode fetched page image: {exc}",
            detail={"chapter_id": chapter_id, "page_index": page_index},
        ) from exc


async def _load_dna(session: AsyncSession, anime_id: str) -> tuple[DNAMetadata, str | None]:
    """Load the latest Visual DNA for *anime_id* as a validated DNAMetadata.

    Args:
        session:  Active async DB session.
        anime_id: UUID string of the anime series.

    Returns:
        A tuple of ``(style_vector, lora_path)``.

    Raises:
        ValidationError: If no ``anime_dna`` row exists yet, or its
                          ``style_vector_path`` is missing/unreadable.
    """
    record = await DNAPersistence.get_latest(session, uuid.UUID(anime_id))
    if record is None:
        raise ValidationError(
            f"No Visual DNA has been extracted yet for anime {anime_id}",
            detail={"anime_id": anime_id},
        )
    if not record.style_vector_path:
        raise ValidationError(
            f"anime_dna row {record.id} has no style_vector_path",
            detail={"anime_id": anime_id, "dna_id": str(record.id)},
        )

    try:
        raw = Path(record.style_vector_path).read_text(encoding="utf-8")
        style_vector = DNAMetadata.model_validate_json(raw)
    except Exception as exc:
        raise ValidationError(
            f"Failed to load style_vector.json at {record.style_vector_path}: {exc}",
            detail={"anime_id": anime_id, "path": record.style_vector_path},
        ) from exc

    return style_vector, record.lora_path


async def _cache_result(cache_key: str, encoded: EncodedImage) -> None:
    """Write the encoded WebP to Redis with the color-cache TTL.

    Args:
        cache_key: The ``color:{manga_id}:{chapter}:{page}`` key.
        encoded:   The encoded WebP result to cache.

    Note:
        Uses a short-lived client rather than ``src.config.redis``'s shared
        pool — see the module docstring for why.
    """
    settings = get_settings()
    client: aioredis.Redis = aioredis.Redis.from_url(settings.redis_url, decode_responses=False)
    try:
        await client.setex(cache_key, settings.color_cache_ttl_seconds, encoded.data)
    finally:
        await client.aclose()


async def _record_attempt_failure(
    celery_task_id: str,
    anime_id: str,
    manga_id: str,
    chapter: str,
    page: str,
    exc: Exception,
    is_final: bool,
) -> None:
    """Best-effort update of the celery_jobs row after a failed attempt.

    Writes an ``audit_logs`` row on the final (non-retryable) failure only,
    same convention as ``dna_extraction.py``'s ``_record_attempt_failure``.

    Args:
        celery_task_id: Celery-assigned task UUID.
        anime_id:        UUID string of the anime series.
        manga_id:        MangaDex manga UUID.
        chapter:         Human-readable chapter label.
        page:            Human-readable page label.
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
                session.add(
                    AuditLog(
                        event_type="inference.failed",
                        actor_id="celery:colorization",
                        entity_id=f"{manga_id}:{chapter}:{page}",
                        entity_type="page",
                        payload={
                            "anime_id": anime_id,
                            "error": str(exc)[:500],
                            "error_type": type(exc).__name__,
                            "celery_task_id": celery_task_id,
                        },
                    )
                )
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
        queue=_DEFAULT_QUEUE,
        status="started",
        priority=9,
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
    encoded: EncodedImage,
    fallback_panels: int,
) -> None:
    """Update the celery_jobs row with the successful outcome.

    Args:
        session:          Active async DB session.
        job_id:            UUID primary key of the celery_jobs row.
        encoded:           The encoded WebP result.
        fallback_panels:   Count of panels that fell back to B&W (F-2.11).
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
        "size_bytes": encoded.size_bytes,
        "in_target_range": encoded.in_target_range,
        "fallback_panels": fallback_panels,
    }
