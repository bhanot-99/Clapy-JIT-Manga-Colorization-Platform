"""src/services/dna_persistence.py

Purpose: DNAPersistence — saves a validated DNAMetadata record to the
         anime_dna table, auto-incrementing the version counter so
         re-extractions never overwrite a prior DNA history.
PRD: F-1.11
Phase: P3.4
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.anime_dna import AnimeDNA
from src.services.dna_serializer import DNAMetadata
from src.utils.exceptions import DatabaseError

logger = structlog.get_logger()


class DNAPersistence:
    """Persist :class:`~src.services.dna_serializer.DNAMetadata` records.

    Writes to the ``anime_dna`` table. Does not commit the transaction —
    the caller (a FastAPI request via ``get_db``, a Celery task, or a test)
    owns the transaction boundary; this class only ``flush``es so the
    generated ``id`` and defaults are available on the returned row.
    """

    @staticmethod
    async def save(
        db: AsyncSession,
        anime_id: uuid.UUID,
        metadata: DNAMetadata,
        style_vector_path: str | None = None,
        lora_path: str | None = None,
    ) -> AnimeDNA:
        """Insert a new ``anime_dna`` row for the given anime and metadata.

        The ``version`` column is auto-incremented from the highest existing
        version for *anime_id* (or set to 1 if this is the first extraction).

        Args:
            db:                Active async DB session.
            anime_id:          UUID of the anime series (FK to anime_metadata.id).
            metadata:          Validated DNA metadata from ``DNASerializer``.
            style_vector_path: Optional path/URL to the persisted style_vector.json.
            lora_path:         Optional path/URL to trained LoRA weights.

        Returns:
            The newly persisted :class:`AnimeDNA` ORM instance (with ``id`` set).

        Raises:
            DatabaseError: If the insert fails.
        """
        log = logger.bind(service="DNAPersistence", anime_id=str(anime_id))

        try:
            next_version = await DNAPersistence._next_version(db, anime_id)

            record = AnimeDNA(
                anime_id=anime_id,
                version=next_version,
                frame_count=metadata.total_frames,
                cluster_count=metadata.n_clusters,
                centroids_json=[c.model_dump() for c in metadata.dominant_colors],
                style_vector_path=style_vector_path,
                lora_path=lora_path,
                extraction_model=metadata.model_name,
                quality_score=DNAPersistence._quality_score(metadata),
            )

            db.add(record)
            await db.flush()
            await db.refresh(record)

            log.info(
                "dna_persisted",
                dna_id=str(record.id),
                version=next_version,
                cluster_count=record.cluster_count,
                frame_count=record.frame_count,
            )
            return record

        except Exception as exc:
            log.error(
                "dna_persistence_failed",
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise DatabaseError(
                f"Failed to persist DNA for anime {anime_id}: {exc}",
                detail={"anime_id": str(anime_id)},
            ) from exc

    @staticmethod
    async def get_latest(db: AsyncSession, anime_id: uuid.UUID) -> AnimeDNA | None:
        """Fetch the most recent ``AnimeDNA`` row for an anime, if any.

        Args:
            db:       Active async DB session.
            anime_id: UUID of the anime series.

        Returns:
            The highest-``version`` :class:`AnimeDNA` row, or ``None`` if no
            DNA has been extracted yet for this anime.
        """
        stmt = (
            select(AnimeDNA)
            .where(AnimeDNA.anime_id == anime_id)
            .order_by(AnimeDNA.version.desc())
            .limit(1)
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    async def _next_version(db: AsyncSession, anime_id: uuid.UUID) -> int:
        """Compute the next version number for an anime's DNA history.

        Args:
            db:       Active async DB session.
            anime_id: UUID of the anime series.

        Returns:
            1 if no prior DNA exists, otherwise the latest version + 1.
        """
        latest = await DNAPersistence.get_latest(db, anime_id)
        return 1 if latest is None else latest.version + 1

    @staticmethod
    def _quality_score(metadata: DNAMetadata) -> float:
        """Compute a 0-1 quality heuristic from cluster-count retention.

        Uses the fraction of requested clusters actually retained (penalising
        memory-guard reductions) as a simple, deterministic proxy for palette
        richness. A dedicated diversity metric (e.g. mean pairwise centroid
        distance) can replace this in a later phase.

        Args:
            metadata: The validated DNA metadata.

        Returns:
            A float in [0.0, 1.0].
        """
        if metadata.requested_clusters <= 0:
            return 0.0
        return round(min(1.0, metadata.n_clusters / metadata.requested_clusters), 4)
