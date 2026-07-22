"""src/services/inference_audit.py

Purpose: log_inference_result — writes an ``audit_logs`` row for a
         finished InferencePipeline run, per PRD F-1.5 ("inference_complete"
         is one of the enumerated audit event types). Mirrors the same
         reusable-service-function shape as
         ``DNAPersistence.save``/the inline audit writes in
         ``dna_extraction.py`` (P3.10): a plain function taking an active
         ``AsyncSession``, meant to be called from within a Celery task's
         session block.

         No Celery task exists yet to call this from —
         ``celery_app/tasks/colorization.py`` is Phase 5.2. This function
         is the concrete piece P4.13 asked for, ready to be wired in once
         that task is built, exactly as P3.10's audit-log calls were
         wired directly into P3.8's `dna_extraction.py` task.
PRD: F-1.5
Phase: P4.13
"""

from __future__ import annotations

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.audit_logs import AuditLog
from src.services.inference_pipeline import InferenceContext, PipelineState

logger = structlog.get_logger()

_EVENT_COMPLETED = "inference.completed"
_EVENT_FAILED = "inference.failed"


async def log_inference_result(
    db: AsyncSession,
    context: InferenceContext,
    *,
    actor_id: str = "celery:colorization",
    celery_task_id: str | None = None,
) -> AuditLog:
    """Build and stage an ``audit_logs`` row summarizing one pipeline run.

    Args:
        db:             Active async DB session. The row is added but not
                         committed — the caller controls the transaction
                         boundary (it may be batched with other writes,
                         same convention as ``dna_extraction.py``).
        context:         The :class:`~src.services.inference_pipeline.InferenceContext`
                         after ``InferencePipeline.run()`` has finished
                         (successfully or not).
        actor_id:         Audit actor label.
        celery_task_id:   Celery-assigned task UUID, if called from a task.

    Returns:
        The staged (not yet committed) :class:`AuditLog` row.

    Raises:
        ValueError: If ``context.state`` is neither COMPLETED nor FAILED —
                    i.e. the pipeline hasn't actually finished running.
    """
    if context.state not in (PipelineState.COMPLETED, PipelineState.FAILED):
        raise ValueError(
            "log_inference_result requires a finished pipeline run, got "
            f"state={context.state.value}"
        )

    event_type = _EVENT_COMPLETED if context.state is PipelineState.COMPLETED else _EVENT_FAILED
    fallback_panels = sum(1 for panel in context.panels if panel.fallback_used)

    payload: dict[str, object] = {
        "anime_id": context.anime_id,
        "chapter": context.chapter,
        "page": context.page,
        "panel_count": len(context.panels),
        "fallback_panels": fallback_panels,
    }
    if celery_task_id:
        payload["celery_task_id"] = celery_task_id
    if context.state is PipelineState.FAILED:
        payload["error"] = (context.error or "")[:500]

    entry = AuditLog(
        event_type=event_type,
        actor_id=actor_id,
        entity_id=f"{context.anime_id}:{context.chapter}:{context.page}",
        entity_type="page",
        payload=payload,
    )
    db.add(entry)

    logger.info(
        "inference_audit_logged",
        event_type=event_type,
        anime_id=context.anime_id,
        chapter=context.chapter,
        page=context.page,
        fallback_panels=fallback_panels,
    )
    return entry
