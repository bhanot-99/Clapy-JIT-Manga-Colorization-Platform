"""ORM model — reading_status table.

Tracks per-user reading progress: which chapter they're on and
the last page they scrolled to. Used by the lookahead engine (Phase 5)
to decide which chapters to pre-colorize.

Phase 1 P1.6.
"""

from __future__ import annotations

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ReadingStatus(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per (user, manga) pair.

    The combination of (user_id, manga_id) is unique: updating the same
    manga for the same user does an upsert.

    Columns
    -------
    id              UUID PK
    user_id         Opaque user identifier (UUID string from JWT sub)
    manga_id        MangaDex manga UUID string
    current_chapter Latest chapter the user opened (e.g. "ch-42")
    current_page    Last page index within that chapter (0-indexed)
    colorization_mode  "auto" | "manual" | "bw"
    created_at / updated_at  auto
    """

    __tablename__ = "reading_status"

    __table_args__ = (UniqueConstraint("user_id", "manga_id", name="uq_reading_status_user_manga"),)

    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    manga_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    current_chapter: Mapped[str | None] = mapped_column(String(50), nullable=True)
    current_page: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    colorization_mode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="auto",
        comment="auto | manual | bw",
    )

    def __repr__(self) -> str:
        return (
            f"<ReadingStatus user={self.user_id:.8} manga={self.manga_id:.8} "
            f"ch={self.current_chapter} pg={self.current_page}>"
        )
