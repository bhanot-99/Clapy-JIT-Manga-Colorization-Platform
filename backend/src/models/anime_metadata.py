"""ORM model — anime_metadata table.

Stores catalog-level info about each anime series. Populated during
Phase 2 ingestion and read by the frontend catalog page.

Phase 1 P1.6.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AnimeMetadata(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per anime series.

    Columns
    -------
    id              UUID PK (v4)
    mal_id          MyAnimeList numeric ID (nullable; unique when set)
    title           Canonical English title
    title_japanese  Japanese title (for display)
    synopsis        Short plot summary
    episode_count   Total episode count (None if ongoing)
    status          "airing" | "finished" | "upcoming"
    cover_url       Remote URL of the key visual
    dna_ready       True once DNA extraction has completed for this series
    source_api      Which external catalog `external_id` refers to (e.g. "mangadex")
    external_id     The manga's UUID in `source_api`'s own catalog — resolves this
                    row to a real MangaDex manga for chapter/page fetches (Phase 8).
                    Nullable: rows without a real source mapping yet (e.g. every
                    current mock-catalog-derived row) simply can't be read for real.
    created_at      Auto-set on insert
    updated_at      Auto-set on update
    """

    __tablename__ = "anime_metadata"

    mal_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title_japanese: Mapped[str | None] = mapped_column(String(255), nullable=True)
    synopsis: Mapped[str | None] = mapped_column(Text, nullable=True)
    episode_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="finished",
        comment="airing | finished | upcoming",
    )
    cover_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    dna_ready: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_api: Mapped[str] = mapped_column(String(50), nullable=False, default="mangadex")
    external_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)

    # Relationships (populated by later phases)
    # anime_dna: Mapped[list["AnimeDNA"]] = relationship(back_populates="anime")

    def __repr__(self) -> str:
        return f"<AnimeMetadata id={self.id!s:.8} title={self.title!r}>"
