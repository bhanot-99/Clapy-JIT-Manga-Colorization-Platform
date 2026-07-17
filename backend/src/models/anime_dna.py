"""ORM model — anime_dna table.

One row per anime series. Stores the extracted "Visual DNA" — the color
palette centroids and serialised style vector used during JIT colorization.

Phase 1 P1.6.  Populated in Phase 3 (dna_extractor.py).
"""

from __future__ import annotations

import uuid

from sqlalchemy import Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AnimeDNA(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Visual DNA record for one anime series.

    Columns
    -------
    id                  UUID PK
    anime_id            FK → anime_metadata.id
    version             Integer version counter (increment on re-extraction)
    frame_count         How many frames were sampled for this DNA
    cluster_count       Number of KMeans clusters used (default 8)
    centroids_json      JSONB array of RGB centroid arrays [[r,g,b], ...]
    style_vector_path   S3/local path to the full style_vector.json
    lora_path           S3 path to the .safetensors LoRA weights (nullable)
    extraction_model    Which extractor version produced this DNA
    quality_score       0–1 float; centroid spread / diversity score
    created_at / updated_at  auto
    """

    __tablename__ = "anime_dna"

    anime_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("anime_metadata.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    frame_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cluster_count: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    centroids_json: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    style_vector_path: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    lora_path: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    extraction_model: Mapped[str] = mapped_column(String(100), nullable=False, default="v1")
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    def __repr__(self) -> str:
        return f"<AnimeDNA id={self.id!s:.8} anime_id={self.anime_id!s:.8} " f"v={self.version}>"
