"""src/routers/catalog.py

Purpose: Real Browse + manga-detail endpoints (Phase 9, P9.6/P9.7/P9.8/P9.9)
         — replaces the mock-only catalog `lib/mock-data.ts` stood in for
         since Phase 7.

         `GET /manga` is a pure MangaDex catalog read — public, and needs
         no local `anime_metadata` row to exist (P9.6's own wording).
         `GET /manga/detail/{external_id}` is the one place a local row
         *does* get created: viewing a manga's detail page is what
         get-or-creates its `anime_metadata` row (so `/read/[anime_id]/...`
         and the rest of the P8-built reading/library stack — all keyed on
         that internal id — have something to key on) and, for a signed-in
         caller, upserts a "plan to read" `reading_status` row the moment
         they look at it, before a single page is read (F-5.13).

         Auth is optional on the detail endpoint (`get_current_user_id_optional`)
         so guests can preview any manga (F-5.6's "public preview allowed")
         while signed-in callers additionally get the Library auto-add.
PRD: F-5.6, F-5.13
Phase: P9 (P9.6, P9.7, P9.8, P9.9)
"""

from __future__ import annotations

import asyncio
import uuid

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.config.security import get_current_user_id_optional
from src.models.anime_metadata import AnimeMetadata
from src.models.reading_status import ReadingStatus
from src.schemas.catalog import MangaDetailResponse, MangaSummary
from src.services.mangadex_client import (
    MangaDexClient,
    MangaListEntry,
    first_readable_chapter,
    readable_chapter_count,
)
from src.utils.exceptions import ExternalAPIError

logger = structlog.get_logger()

router = APIRouter(prefix="/manga", tags=["catalog"])

# Bounds how many chapter-feed lookups Browse fires at once when filtering
# out licensed-only titles (below) — keeps a full catalog page well inside
# MangaDex's per-minute quota instead of bursting one request per title.
_MAX_CONCURRENT_READABILITY_CHECKS = 5


async def _is_readable(client: MangaDexClient, external_id: str) -> bool:
    """Best-effort "does this title have any real hosted pages" check.

    Fails open (keeps the title visible) on any error — a MangaDex hiccup
    or rate-limit trip shouldn't take down Browse; `routers/reader.py`'s
    per-chapter 404 remains the correctness backstop if a licensed-only
    title still slips through here.
    """
    try:
        feed = await client.get_chapter_feed(external_id)
    except Exception as exc:  # noqa: BLE001 -- best-effort filter, fail open
        logger.warning("catalog_readability_check_failed", external_id=external_id, error=str(exc))
        return True
    return readable_chapter_count(feed) > 0


def _to_summary(entry: MangaListEntry, chapter_count: int | None = None) -> MangaSummary:
    return MangaSummary(
        id=entry.external_id,
        title=entry.title,
        synopsis=entry.synopsis,
        status=entry.status,
        cover_url=entry.cover_url,
        mal_id=entry.mal_id,
        chapter_count=chapter_count,
    )


@router.get(
    "",
    response_model=list[MangaSummary],
    summary="Real MangaDex popular catalog — no local anime_metadata row required",
)
async def get_catalog(
    limit: int = Query(default=24, ge=1, le=100),
    q: str | None = Query(default=None, description="Optional title search"),
) -> list[MangaSummary]:
    """Browse (P9.6/P9.7) — a live, public MangaDex catalog listing.

    Args:
        limit: Max results. Defaults to 24 — MangaDex's own
               `hasAvailableChapters` filter isn't reliable enough on its
               own (a title can pass it and still have every chapter
               licensed-only, page_count 0 — see `_is_readable`), so each
               result here also gets a live per-title readability check;
               this default (1 + up to 24 MangaDex calls per Browse load)
               still sits well inside the 60/min quota at this project's
               scale while leaving enough titles after the filter that
               Browse doesn't read as near-empty.
        q:     Optional title search string.

    Returns:
        Up to *limit* real MangaDex titles with at least one real hosted
        chapter, ordered by follower count (or title-search relevance
        when *q* is given).
    """
    async with MangaDexClient() as client:
        entries = await client.get_popular(limit=limit, query=q)

        semaphore = asyncio.Semaphore(_MAX_CONCURRENT_READABILITY_CHECKS)

        async def _check(entry: MangaListEntry) -> bool:
            async with semaphore:
                return await _is_readable(client, entry.external_id)

        readable = await asyncio.gather(*(_check(entry) for entry in entries))

    return [_to_summary(entry) for entry, ok in zip(entries, readable, strict=True) if ok]


async def _get_or_create_anime(db: AsyncSession, entry: MangaListEntry) -> AnimeMetadata:
    """Fetch the local `anime_metadata` row mapped to *entry*, creating it if absent.

    The only place a local row is created from Browse/detail — Browse
    listing itself stays a pure MangaDex read (P9.6).
    """
    stmt = select(AnimeMetadata).where(AnimeMetadata.external_id == entry.external_id)
    anime = (await db.execute(stmt)).scalar_one_or_none()
    if anime is not None:
        return anime

    anime = AnimeMetadata(
        title=entry.title,
        synopsis=entry.synopsis,
        status=entry.status,
        cover_url=entry.cover_url,
        mal_id=entry.mal_id,
        source_api="mangadex",
        external_id=entry.external_id,
    )
    db.add(anime)
    await db.commit()
    await db.refresh(anime)
    return anime


async def _add_plan_to_read(db: AsyncSession, user_id: str, manga_id: str) -> bool:
    """Upsert a "plan to read" `reading_status` row for (user, manga) if none exists yet.

    Never overwrites real progress — only inserts when the pair has no row
    at all (F-5.13: viewing adds it, it doesn't reset it).

    Returns:
        True if a new row was inserted, False if one already existed.
    """
    stmt = select(ReadingStatus).where(
        ReadingStatus.user_id == user_id, ReadingStatus.manga_id == manga_id
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        return False

    db.add(ReadingStatus(user_id=user_id, manga_id=manga_id, current_chapter=None, current_page=0))
    await db.commit()
    return True


@router.get(
    "/{anime_id}",
    response_model=MangaSummary,
    summary="Local anime_metadata lookup by internal id — no MangaDex round-trip",
)
async def get_anime_metadata(anime_id: str, db: AsyncSession = Depends(get_db)) -> MangaSummary:
    """Cheap local-only manga metadata lookup by `anime_metadata.id`.

    Distinct from `/manga/detail/{external_id}`: the reader page (`/read/
    [anime_id]/[chapter]`) already knows the internal id (it's the route's
    own param) and just needs the title/cover/synopsis to render its
    header — no MangaDex call, no Library side effect.

    Raises:
        HTTPException 404: Unknown or malformed *anime_id*.
    """
    try:
        anime = await db.get(AnimeMetadata, uuid.UUID(anime_id))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Unknown anime_id."
        ) from exc
    if anime is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown anime_id.")

    return MangaSummary(
        id=str(anime.id),
        title=anime.title,
        synopsis=anime.synopsis,
        status=anime.status,
        cover_url=anime.cover_url,
        mal_id=anime.mal_id,
        chapter_count=anime.episode_count,
    )


@router.get(
    "/detail/{external_id}",
    response_model=MangaDetailResponse,
    summary="Manga detail page — get-or-creates the local row, auto-adds to Library if signed in",
)
async def get_manga_detail(
    external_id: str,
    user_id: str | None = Depends(get_current_user_id_optional),
    db: AsyncSession = Depends(get_db),
) -> MangaDetailResponse:
    """Real detail-page data (P9.5/P9.8/P9.9).

    Args:
        external_id: MangaDex manga UUID (what Browse cards link on).
        user_id:     Resolved from the caller's JWT if present, else `None`
                     (guests can view; only a real account gets auto-added
                     to Library).
        db:          Injected async session.

    Raises:
        HTTPException 404: Unknown MangaDex manga id.
    """
    async with MangaDexClient() as client:
        try:
            entry = await client.get_manga_by_id(external_id)
        except ExternalAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Manga not found on MangaDex."
            ) from exc

        chapter_count: int | None = None
        first_chapter: str | None = None
        try:
            feed = await client.get_chapter_feed(external_id)
            # Not len(feed) — that counts every listed entry, including
            # chapters that are licensed-only (every duplicate release
            # page_count == 0), which misleadingly showed as e.g. "24
            # chapters" with nothing real behind any of them.
            chapter_count = readable_chapter_count(feed)
            # The actual chapter label "Start reading" should link to —
            # not assumed to be "1" (see first_readable_chapter docstring).
            first_chapter = first_readable_chapter(feed)
        except Exception as exc:  # noqa: BLE001 -- chapter count is a nice-to-have, not required
            logger.warning(
                "catalog_detail_chapter_count_failed", external_id=external_id, error=str(exc)
            )

    anime = await _get_or_create_anime(db, entry)

    plan_to_read_added = False
    if user_id is not None:
        plan_to_read_added = await _add_plan_to_read(db, user_id, external_id)

    summary = _to_summary(entry, chapter_count=chapter_count)
    return MangaDetailResponse(
        **summary.model_dump(),
        anime_id=str(anime.id),
        plan_to_read_added=plan_to_read_added,
        first_chapter=first_chapter,
    )
