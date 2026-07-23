"""ORM models package.

Import all models here so that:
  1. Alembic's ``autogenerate`` can discover them via ``Base.metadata``.
  2. Application code can do ``from src.models import AnimeMetadata`` etc.

Phase 1 P1.6.
"""

from src.models.anime_dna import AnimeDNA
from src.models.anime_metadata import AnimeMetadata
from src.models.audit_logs import AuditLog
from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from src.models.celery_jobs import CeleryJob
from src.models.reading_status import ReadingStatus
from src.models.users import User

__all__ = [
    "Base",
    "TimestampMixin",
    "UUIDPrimaryKeyMixin",
    "AnimeMetadata",
    "AnimeDNA",
    "ReadingStatus",
    "CeleryJob",
    "AuditLog",
    "User",
]
