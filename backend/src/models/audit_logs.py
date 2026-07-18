"""ORM model — audit_logs table.

Immutable append-only record of every significant action in the system:
DNA extractions, inference runs, cache events, auth decisions, admin ops.

Phase 1 P1.6.  Written throughout Phases 3–6.
"""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AuditLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable audit trail row.

    Design rules:
    - Rows are never updated or deleted.
    - ``actor_id`` is nullable to support system-initiated events.
    - ``payload`` is a free-form JSONB dict; keep it small.

    Columns
    -------
    id          UUID PK
    event_type  Dot-separated event name (e.g. "dna.extracted", "page.colorized",
                "auth.login", "cache.miss", "admin.purge")
    actor_id    user_id or service name that triggered the event (nullable)
    entity_id   Primary entity affected (e.g. manga_id, celery_job_id)
    entity_type Friendly label for entity_id (e.g. "anime", "page", "job")
    payload     JSONB — additional event context (keep PII-free)
    ip_address  Client IP (nullable; from X-Forwarded-For)
    user_agent  Client user-agent string (nullable)
    created_at  Timestamp of the event (auto)
    updated_at  Same as created_at for audit rows (auto)
    """

    __tablename__ = "audit_logs"

    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id!s:.8} event={self.event_type!r} " f"actor={self.actor_id!r}>"
