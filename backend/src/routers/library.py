"""src/routers/library.py

Purpose: Library router (P8.11) — the real backend behind `/library`:
         every `reading_status` row the caller has, joined to its manga
         and current colorization state. Matches `lib/api.ts`'s existing
         `fetchLibrary()` URL (`/reading-status`, already the stubbed
         real-endpoint path from P7) exactly, so the frontend needed no
         URL change to swap off mock data.

         `status` derivation: `"bw"` if the reader opted out
         (`colorization_mode == "bw"`); otherwise `"ready"` if the exact
         page they're on is already cached, else `"live"` (colorizing —
         this is what P8.12's login-triggered dispatch is meant to turn
         into `"ready"` by the time this endpoint is actually called).
PRD: F-5.8
Phase: P8 (P8.11)
"""

from __future__ import annotations

from typing import Literal

import structlog
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.config.security import get_current_user_id
from src.config.settings import get_settings
from src.middleware.rate_limit import limiter, user_or_ip_key
from src.models.anime_metadata import AnimeMetadata
from src.models.reading_status import ReadingStatus
from src.schemas.library import LibraryEntry, LibraryMangaSummary
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import MangaDexClient

logger = structlog.get_logger()

router = APIRouter(tags=["library"])


@router.get(
    "/reading-status",
    response_model=list[LibraryEntry],
    summary="The caller's in-progress series, auto-populated from reading_status",
)
@limiter.limit(get_settings().rate_limit_per_user, key_func=user_or_ip_key, override_defaults=False)
async def get_library(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> list[LibraryEntry]:
    """Every `reading_status` row for the caller, with live colorization state.

    Args:
        request: Injected by slowapi's per-user rate-limit decorator (P10.7).
        user_id: Resolved from the caller's JWT.
        db:      Injected async session.

    Returns:
        One :class:`LibraryEntry` per manga the caller has started reading.
        Rows whose manga has no real MangaDex mapping, or whose saved
        chapter no longer resolves in the feed, are skipped rather than
        raising — one bad row must not break the whole library (fail open,
        Architecture.md principle #5).
    """
    stmt = select(ReadingStatus).where(ReadingStatus.user_id == user_id)
    rows = (await db.execute(stmt)).scalars().all()

    cache = CacheManager()
    entries: list[LibraryEntry] = []

    for row in rows:
        anime_stmt = select(AnimeMetadata).where(AnimeMetadata.external_id == row.manga_id)
        anime = (await db.execute(anime_stmt)).scalar_one_or_none()
        if anime is None:
            continue

        if row.current_chapter is None:
            # "Plan to read" (P9.9, F-5.13) — viewed but never opened a
            # chapter yet, so there's no chapter feed to check against.
            entries.append(
                LibraryEntry(
                    manga=LibraryMangaSummary(
                        id=str(anime.id),
                        title=anime.title,
                        cover_url=anime.cover_url,
                        episode_count=anime.episode_count,
                    ),
                    chapter=None,
                    page=None,
                    total_pages=None,
                    colorization_mode=row.colorization_mode,  # type: ignore[arg-type]
                    status="plan_to_read",
                )
            )
            continue

        try:
            async with MangaDexClient() as client:
                feed = await client.get_chapter_feed(row.manga_id)
        except (
            Exception
        ) as exc:  # noqa: BLE001 -- one manga's MangaDex failure must not break the library
            logger.warning("library_chapter_feed_failed", manga_id=row.manga_id, error=str(exc))
            continue

        entry = next((c for c in feed if c.chapter_num == row.current_chapter), None)
        if entry is None:
            continue

        entry_status: Literal["ready", "live", "bw"]
        if row.colorization_mode == "bw":
            entry_status = "bw"
        else:
            colorized = await cache.exists_colorized_page(
                row.manga_id, row.current_chapter, str(row.current_page)
            )
            entry_status = "ready" if colorized else "live"

        entries.append(
            LibraryEntry(
                manga=LibraryMangaSummary(
                    id=str(anime.id),
                    title=anime.title,
                    cover_url=anime.cover_url,
                    episode_count=anime.episode_count,
                ),
                chapter=row.current_chapter,
                page=row.current_page,
                total_pages=entry.page_count,
                colorization_mode=row.colorization_mode,  # type: ignore[arg-type]
                status=entry_status,
            )
        )

    return entries
