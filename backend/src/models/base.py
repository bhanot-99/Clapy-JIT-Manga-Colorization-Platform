"""SQLAlchemy ORM models.

Phase 1 P1.6 will populate this with: anime_metadata, anime_dna,
reading_status, celery_jobs, audit_logs.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
