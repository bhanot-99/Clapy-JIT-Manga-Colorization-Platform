"""ORM model — celery_jobs table.

Persistent record of every Celery task dispatched. Acts as the DLQ
(dead-letter queue) for failed tasks and the audit log for completed ones.

Phase 1 P1.6.  Written by Phase 5 task wrappers.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CeleryJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per Celery task dispatch.

    Statuses
    --------
    pending   → Task has been enqueued but not started.
    started   → Worker picked it up.
    success   → Completed without error.
    failed    → Exhausted all retries; moved to DLQ.
    revoked   → Manually cancelled.

    Columns
    -------
    id              UUID PK (our internal ID, not Celery's task ID)
    celery_task_id  Celery-assigned UUID string
    task_name       Dotted task path (e.g. "src.celery_app.tasks.colorization.colorize_page")
    queue           Which Celery queue ("high" | "low" | "extraction" | "dlq")
    status          See above
    priority        0 (highest) – 9 (lowest)
    args_json       JSONB snapshot of task positional args
    kwargs_json     JSONB snapshot of task keyword args
    result_json     JSONB of the return value on success
    error_msg       Exception message on failure
    retry_count     How many times this task has been retried
    max_retries     Max retries configured for this task type
    started_at      When the worker picked it up
    finished_at     When it completed (success or final failure)
    duration_s      Wall-clock seconds for the task
    created_at / updated_at  auto
    """

    __tablename__ = "celery_jobs"

    celery_task_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    task_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    queue: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="low",
        comment="high | low | extraction | dlq",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        index=True,
        comment="pending | started | success | failed | revoked",
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    args_json: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    kwargs_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    result_json: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)

    def __repr__(self) -> str:
        return f"<CeleryJob id={self.id!s:.8} task={self.task_name!r} " f"status={self.status!r}>"
