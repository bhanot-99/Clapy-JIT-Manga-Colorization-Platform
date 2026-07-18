"""SQLAlchemy ORM models — declarative base + shared mixins.

Phase 1 P1.6.

All models live in src/models/. This module exports:
  - ``Base``         — DeclarativeBase; all models inherit from it.
  - ``TimestampMixin`` — created_at / updated_at columns.
  - ``UUIDPrimaryKeyMixin`` — uuid4 primary key.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all ORM models.

    All tables that inherit this base will be picked up by Alembic's
    ``autogenerate`` because their metadata is registered here.
    """


class TimestampMixin:
    """Mixin that adds ``created_at`` and ``updated_at`` to any model."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class UUIDPrimaryKeyMixin:
    """Mixin that adds a UUID v4 primary key column named ``id``."""

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )
