"""src/routers/reader.py

Purpose: The real implementation of Architecture.md §3's request lifecycle
         diagram (T=0 -> T=3.1s) — "open a chapter" resolves a real
         MangaDex chapter, dispatches colorization for whatever isn't
         already cached, and returns something `<img src>` can load
         (Phase 8 prerequisite for P8.1-P8.5's reader hooks).

         `GET /{anime_id}/chapter/{chapter}` requires `anime_metadata.
         external_id` to already be set (P8's `source_api`/`external_id`
         migration) — 404s otherwise, since there is no real MangaDex
         mapping to resolve against (every current mock-catalog-derived
         row has none).

         Known, accepted simplification (not built here — would duplicate
         `LookaheadEngine`'s existing in-flight dedup, out of scope for
         this pass per rules.md B14): re-opening the same not-yet-colorized
         chapter before its pages finish can dispatch `colorize_page` again
         for the same page. `colorize_page` is deterministic (seeded by
         `derive_seed`), so a duplicate dispatch just recomputes the same
         result and re-caches it — wasted GPU work, not a correctness bug.
PRD: F-5.1, F-5.2, F-5.3, F-5.7
Phase: P8 (prerequisite for P8.1-P8.5)
"""

from __future__ import annotations

import uuid
from typing import Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.config.security import get_current_user_id
from src.models.anime_metadata import AnimeMetadata
from src.models.reading_status import ReadingStatus
from src.schemas.reader import ChapterPage, ChapterPagesResponse
from src.services.bw_proxy_cache import BWProxyCache
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import ChapterFeedEntry, MangaDexClient
from src.services.priority_router import PriorityRouter

logger = structlog.get_logger()

router = APIRouter(prefix="/manga", tags=["reader"])


async def _load_mapped_anime(db: AsyncSession, anime_id: str) -> AnimeMetadata:
    """Fetch *anime_id* and confirm it has a real MangaDex mapping.

    Raises:
        HTTPException 404: Unknown id, or no `external_id` set yet.
    """
    try:
        anime = await db.get(AnimeMetadata, uuid.UUID(anime_id))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Unknown anime_id."
        ) from exc
    if anime is None or not anime.external_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This series has no real MangaDex mapping yet (anime_metadata.external_id unset).",
        )
    return anime


async def _resolve_chapter(
    client: MangaDexClient, manga_external_id: str, chapter: str
) -> ChapterFeedEntry:
    feed = await client.get_chapter_feed(manga_external_id)
    entry = next((c for c in feed if c.chapter_num == chapter), None)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Chapter {chapter!r} not found."
        )
    return entry


async def _upsert_reading_status(
    db: AsyncSession, user_id: str, manga_id: str, chapter: str
) -> ReadingStatus:
    """Insert-or-update the caller's progress row for *manga_id*.

    ``PriorityRouter.dispatch`` requires a real `ReadingStatus` row to
    decide high vs. low priority — this is the minimal slice of P8.9's
    "save progress" behavior needed for that; P8.9 builds the full
    restore-on-load frontend hook on top of this same upsert.
    """
    stmt = select(ReadingStatus).where(
        ReadingStatus.user_id == user_id, ReadingStatus.manga_id == manga_id
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        existing.current_chapter = chapter
        await db.flush()
        return existing

    row = ReadingStatus(user_id=user_id, manga_id=manga_id, current_chapter=chapter, current_page=0)
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row


def _bw_url(anime_id: str, chapter: str, index: int, chapter_id: str) -> str:
    return (
        f"/manga/{anime_id}/chapter/{chapter}/page/{index}/image?variant=bw&chapter_id={chapter_id}"
    )


def _colorized_url(anime_id: str, chapter: str, index: int) -> str:
    return f"/manga/{anime_id}/chapter/{chapter}/page/{index}/image?variant=colorized"


@router.get(
    "/{anime_id}/chapter/{chapter}",
    response_model=ChapterPagesResponse,
    summary="Open a chapter — resolves MangaDex pages, dispatches colorization for cache misses",
)
async def get_chapter_pages(
    anime_id: str,
    chapter: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> ChapterPagesResponse:
    """Real implementation of Architecture.md §3's request lifecycle (T=0 -> T=3.1s).

    Args:
        anime_id: ``anime_metadata.id`` — what `/read/[id]/[chapter]` navigates on.
        chapter:  Chapter label as MangaDex reports it (e.g. ``"5"``).
        user_id:  Resolved from the caller's JWT.
        db:       Injected async session.

    Returns:
        Every page's B&W/colorized URLs and whether colorization is done.
    """
    anime = await _load_mapped_anime(db, anime_id)

    async with MangaDexClient() as client:
        entry = await _resolve_chapter(client, anime.external_id, chapter)  # type: ignore[arg-type]

    reading_status = await _upsert_reading_status(db, user_id, anime.external_id, chapter)  # type: ignore[arg-type]
    await db.commit()

    cache = CacheManager()
    priority_router = PriorityRouter()
    pages: list[ChapterPage] = []

    for index in range(entry.page_count):
        page_label = str(index)
        colorized = await cache.exists_colorized_page(anime.external_id, chapter, page_label)  # type: ignore[arg-type]
        bw_url = _bw_url(anime_id, chapter, index, entry.chapter_id)

        if colorized:
            pages.append(
                ChapterPage(
                    index=index,
                    status="colorized",
                    bw_url=bw_url,
                    colorized_url=_colorized_url(anime_id, chapter, index),
                )
            )
            continue

        priority_router.dispatch(
            anime_id=anime_id,
            manga_id=anime.external_id,  # type: ignore[arg-type]
            chapter_id=entry.chapter_id,
            chapter=chapter,
            page=page_label,
            page_index=index,
            reading_status=reading_status,
            requesting_user_id=user_id,
        )
        pages.append(
            ChapterPage(index=index, status="colorizing", bw_url=bw_url, colorized_url=None)
        )

    logger.info(
        "chapter_opened",
        anime_id=anime_id,
        chapter=chapter,
        user_id=user_id,
        page_count=entry.page_count,
        dispatched=sum(1 for p in pages if p.status == "colorizing"),
    )
    return ChapterPagesResponse(chapter_id=entry.chapter_id, pages=pages)


@router.get(
    "/{anime_id}/chapter/{chapter}/page/{index}/image",
    summary="Stream one page's B&W or colorized image bytes",
)
async def get_page_image(
    anime_id: str,
    chapter: str,
    index: int,
    variant: Literal["bw", "colorized"] = "bw",
    chapter_id: str | None = None,
    _user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve raw image bytes for one page — what `<img src>` actually points at.

    Args:
        anime_id:    ``anime_metadata.id``.
        chapter:     Chapter label.
        index:       0-based page index.
        variant:     ``"bw"`` (default) or ``"colorized"``.
        chapter_id:  MangaDex chapter UUID, if already known (the
                     chapter-open response includes it in every `bw_url` it
                     builds) — skips a redundant `get_chapter_feed` call.
                     Resolved the slow way if omitted (e.g. a direct hit).
        _user_id:    Resolved from the caller's JWT (auth gate only).
        db:          Injected async session.

    Returns:
        Raw image bytes with the correct content type.

    Raises:
        HTTPException 404: Unknown mapping/chapter, or `variant="colorized"`
                            before colorization has finished.
    """
    anime = await _load_mapped_anime(db, anime_id)
    page_label = str(index)

    if variant == "colorized":
        data = await CacheManager().get_colorized_page(anime.external_id, chapter, page_label)  # type: ignore[arg-type]
        if data is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not colorized yet.")
        return Response(content=data, media_type="image/webp")

    resolved_chapter_id = chapter_id
    if resolved_chapter_id is None:
        async with MangaDexClient() as client:
            entry = await _resolve_chapter(client, anime.external_id, chapter)  # type: ignore[arg-type]
        resolved_chapter_id = entry.chapter_id

    page = await BWProxyCache().get_or_fetch(resolved_chapter_id, index)
    return Response(content=page.content, media_type=page.content_type)
