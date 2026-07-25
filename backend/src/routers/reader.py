"""src/routers/reader.py

Purpose: The real implementation of Architecture.md §3's request lifecycle
         diagram (T=0 -> T=3.1s) — "open a chapter" resolves a real
         MangaDex chapter, dispatches colorization for whatever isn't
         already cached, triggers lookahead pre-colorization for the
         chapters after it (F-3.4's first real caller), and returns
         something `<img src>` can load (P8.1-P8.5, P8.7).

         `GET /{anime_id}/chapter/{chapter}` requires `anime_metadata.
         external_id` to already be set (P8's `source_api`/`external_id`
         migration) — 404s otherwise, since there is no real MangaDex
         mapping to resolve against (every current mock-catalog-derived
         row has none).

         Also owns reading-progress persistence (P8.9's real backend:
         `GET`/`PATCH .../progress`) and the colorized/simple mode write
         (P8.8) — both are just `reading_status` reads/writes, the same
         table `get_chapter_pages` already upserts into.

         Known, accepted simplification (not built here — would duplicate
         `LookaheadEngine`'s existing in-flight dedup, out of scope for
         this pass per rules.md B14): re-opening the same not-yet-colorized
         chapter before its pages finish can dispatch `colorize_page` again
         for the same page. `colorize_page` is deterministic (seeded by
         `derive_seed`), so a duplicate dispatch just recomputes the same
         result and re-caches it — wasted GPU work, not a correctness bug.
PRD: F-5.1, F-5.2, F-5.3, F-5.7, F-3.4, F-5.10
Phase: P8 (P8.1-P8.5 prerequisite, P8.7, P8.8, P8.9, P8.10)
"""

from __future__ import annotations

import hashlib
import time
import uuid
from typing import Literal
from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.config.security import allow_signed_url_or_jwt, get_current_user_id
from src.config.settings import get_settings
from src.middleware.rate_limit import limiter, user_or_ip_key
from src.models.anime_dna import AnimeDNA
from src.models.anime_metadata import AnimeMetadata
from src.models.reading_status import ReadingStatus
from src.schemas.reader import (
    ChapterPage,
    ChapterPagesResponse,
    ReadingProgress,
    ReadingProgressUpdate,
)
from src.services.bw_proxy_cache import BWProxyCache
from src.services.cache_manager import CacheManager
from src.services.lookahead_engine import LookaheadEngine, UpcomingChapter
from src.services.mangadex_client import ChapterFeedEntry, MangaDexClient
from src.services.priority_router import PriorityRouter
from src.utils.signed_url import build_signed_url, is_signed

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
) -> tuple[list[ChapterFeedEntry], ChapterFeedEntry]:
    """Fetch the full chapter feed and find *chapter* within it.

    Returns the whole ordered feed alongside the matched entry — callers
    that only need the one entry (``get_page_image``) just discard the
    first element; callers that also need prev/next adjacency or a
    lookahead candidate list (``get_chapter_pages``) get both without a
    second network round-trip.

    Found live (Session 26, against a real MangaDex title with duplicate
    releases): MangaDex commonly lists more than one entry for the same
    chapter number — different scanlation groups, or an official release
    that's an external link with no real MangaDex-hosted pages at all
    (``page_count == 0``). Picking whichever happens to sort first would
    silently resolve to a real-looking chapter with zero real pages, so
    matches are ranked page_count-descending and the richest one wins.

    Found live (Session 28): some popular titles (verified against a real
    MangaDex title this session) have *every* duplicate for a chapter
    number at ``page_count == 0`` — the manga is licensed and only
    available through external readers (webnovel.com, pocketcomics.com,
    etc.), with nothing real hosted on MangaDex to colorize at all. Silently
    returning that 0-page entry previously produced an empty ``pages: []``
    the frontend had no way to distinguish from "still loading," which
    combined with a `|| fallback` bug there to render an infinite loop of
    fake placeholder pages. Raising 404 here instead makes this an honest,
    surfaced error for both callers (`get_chapter_pages`, `get_page_image`).
    """
    feed = await client.get_chapter_feed(manga_external_id)
    matches = [c for c in feed if c.chapter_num == chapter]
    if not matches:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Chapter {chapter!r} not found."
        )
    entry = max(matches, key=lambda c: c.page_count)
    if entry.page_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Chapter {chapter!r} has no pages hosted on MangaDex — "
                "this title is only available through external (licensed) readers."
            ),
        )
    return feed, entry


def _adjacent_chapters(feed: list[ChapterFeedEntry], chapter: str) -> tuple[str | None, str | None]:
    """Return (prev_chapter, next_chapter) labels from the feed's own ordering."""
    index = next((i for i, c in enumerate(feed) if c.chapter_num == chapter), None)
    if index is None:
        return None, None
    prev_chapter = feed[index - 1].chapter_num if index > 0 else None
    next_chapter = feed[index + 1].chapter_num if index + 1 < len(feed) else None
    return prev_chapter, next_chapter


def _as_upcoming_chapters(feed: list[ChapterFeedEntry]) -> list[UpcomingChapter]:
    """Adapt the feed into `LookaheadEngine`'s `UpcomingChapter` shape.

    `LookaheadEngine.build_plan` compares chapter numbers as `int` — most
    manga chapters are whole numbers, but MangaDex also has non-integer
    "side chapters" (e.g. "10.5"). Those are simply excluded from lookahead
    consideration (a performance optimization, not a correctness path —
    "fail open" per Architecture.md principle #5) rather than widening
    `LookaheadEngine`'s already-tested `int` contract for an edge case.
    """
    upcoming: list[UpcomingChapter] = []
    for entry in feed:
        try:
            chapter_num = int(entry.chapter_num)
        except ValueError:
            continue
        upcoming.append(
            UpcomingChapter(
                chapter_id=entry.chapter_id, chapter_num=chapter_num, page_count=entry.page_count
            )
        )
    return upcoming


async def _next_chapter_ready(
    cache: CacheManager, manga_id: str, next_entry: ChapterFeedEntry | None
) -> bool:
    """True once every page of the next chapter is already cached (P8.7)."""
    if next_entry is None:
        return False
    for index in range(next_entry.page_count):
        if not await cache.exists_colorized_page(manga_id, next_entry.chapter_num, str(index)):
            return False
    return next_entry.page_count > 0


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


async def _save_progress(
    db: AsyncSession,
    user_id: str,
    manga_id: str,
    chapter: str,
    page: int,
    colorization_mode: str | None,
) -> ReadingStatus:
    """Insert-or-update the caller's chapter/page/mode for *manga_id* (P8.9, P8.8).

    Unlike `_upsert_reading_status` (chapter-open's lighter touch, which
    never overwrites `current_page`), this is the explicit "save my exact
    position" write `useReadingProgress` calls on every page change.
    """
    stmt = select(ReadingStatus).where(
        ReadingStatus.user_id == user_id, ReadingStatus.manga_id == manga_id
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        existing.current_chapter = chapter
        existing.current_page = page
        if colorization_mode is not None:
            existing.colorization_mode = colorization_mode
        await db.flush()
        await db.commit()
        return existing

    row = ReadingStatus(
        user_id=user_id,
        manga_id=manga_id,
        current_chapter=chapter,
        current_page=page,
        colorization_mode=colorization_mode or "auto",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def _image_url(anime_id: str, chapter: str, index: int, params: dict[str, str]) -> str:
    """Build one page's bytes URL, signed when the experiment is enabled.

    Signing here — inside the cheap, fully-authenticated JSON manifest call —
    is `streaming_technique.md` Step 2/5 applied to Clapy: the origin mints
    authorization once per chapter open, and the bytes route then needs no
    request header, so `<img src>` can load it natively. With the flag off
    this emits exactly the unsigned URLs it always did, and the bytes route's
    header-auth path handles them.
    """
    path = f"/manga/{anime_id}/chapter/{chapter}/page/{index}/image"
    if get_settings().enable_signed_image_urls:
        return build_signed_url(path, params)
    return f"{path}?{urlencode(sorted(params.items()))}"


def _bw_url(anime_id: str, chapter: str, index: int, chapter_id: str, manga_id: str) -> str:
    """Proxy URL for one B&W page.

    Carries `manga_id` so the bytes route can build its cache key without a
    Postgres round-trip (Step B). Safe because the value is inside the signed
    payload — a caller can read it, but cannot substitute another series'.
    """
    return _image_url(
        anime_id,
        chapter,
        index,
        {"variant": "bw", "chapter_id": chapter_id, "manga_id": manga_id},
    )


def _colorized_url(anime_id: str, chapter: str, index: int, manga_id: str, dna_version: int) -> str:
    """Colorized URL for one page, content-addressed by DNA version.

    `dna_v` is what makes an `immutable` cache header honest here (Step B).
    Colorized output is deterministic for a given DNA (seeds come from
    `derive_seed`), but re-extracting a series' DNA legitimately changes the
    bytes — bumping `anime_dna.version` then changes the URL too, so a cached
    copy is bypassed rather than served stale. Without this the only safe
    header would be a revalidating one, which still costs a round-trip per
    page and defeats the point.
    """
    return _image_url(
        anime_id,
        chapter,
        index,
        {"variant": "colorized", "manga_id": manga_id, "dna_v": str(dna_version)},
    )


async def _dna_version(db: AsyncSession, anime_id: str) -> int:
    """Current `anime_dna.version` for *anime_id*, or 0 if no DNA exists yet.

    One query per chapter open — which Step B trades *against* the one query
    per image it removes from `get_page_image` (37 pages on the benchmarked
    chapter, so 37 queries become 1).
    """
    try:
        parsed = uuid.UUID(anime_id)
    except ValueError:
        return 0
    stmt = select(AnimeDNA.version).where(AnimeDNA.anime_id == parsed)
    version = (await db.execute(stmt)).scalars().first()
    return int(version) if version is not None else 0


async def _direct_page_urls(client: MangaDexClient, chapter_id: str) -> list[str]:
    """Resolve MangaDex @Home direct image URLs for every page (Step C).

    `streaming_technique.md` Step 3/4 is "let the client fetch bytes from the
    CDN node that already holds them, instead of routing them through the
    origin". MangaDex's `/at-home/server` response is already exactly that
    manifest — Clapy has been resolving it server-side and then throwing the
    URLs away, re-serving every byte itself. Handing them to the reader
    removes this origin from the B&W byte path entirely.

    Uses the `data-saver` variant to match what `get_page_image` serves the
    reader today, so this changes *where* the bytes come from, not which
    bytes.

    Fail-open (Architecture.md principle #5): any @Home failure returns an
    empty list, the manifest omits `bw_direct_url`, and the reader silently
    uses the proxy URL it already has. A slower read beats a broken one.

    Note these URLs are short-lived — MangaDex rotates @Home assignments —
    which is exactly why `bw_url` is still sent alongside as the fallback
    rather than replaced.
    """
    if not get_settings().enable_direct_cdn_urls:
        return []
    try:
        server = await client.get_at_home_server(chapter_id)
    except Exception as exc:  # noqa: BLE001 — fail open, never break a chapter open
        logger.warning("at_home_resolve_failed", chapter_id=chapter_id, error=str(exc))
        return []
    return [
        f"{server.base_url}/data-saver/{server.chapter_hash}/{filename}"
        for filename in server.data_saver_filenames
    ]


def _cache_headers(
    content: bytes, expires_at: int | None, now: int | None = None
) -> dict[str, str]:
    """Build `Cache-Control`/`ETag` for a page-image response (Step B).

    `max-age` is deliberately capped at the signature's own remaining life:
    the URL *is* the authorization, so letting a cached copy outlive it would
    hand out bytes the signature no longer covers. `immutable` is what tells
    the browser not to revalidate at all inside that window — the actual
    mechanism that takes repeat views off this origin, and only defensible
    because these URLs are content-addressed (see `_colorized_url`).

    Unsigned (header-auth) responses get a bare `ETag` and no `Cache-Control`:
    the frontend has to fetch those through JS into an uncacheable `blob:`
    anyway, so advertising a lifetime would be a claim nothing can use.
    """
    etag = f'"{hashlib.sha256(content).hexdigest()[:32]}"'
    if expires_at is None:
        return {"ETag": etag}

    current = now if now is not None else int(time.time())
    max_age = max(0, expires_at - current)
    return {"ETag": etag, "Cache-Control": f"public, max-age={max_age}, immutable"}


def _image_response(
    content: bytes,
    media_type: str,
    request: Request,
    expires_at: int | None,
) -> Response:
    """Return *content*, or a bare 304 when the caller already holds it.

    The 304 path matters for the header-auth callers and for any CDN in front
    of this route: `immutable` stops a browser re-asking within the window,
    but anything that *does* re-ask still shouldn't have to re-download bytes
    it already has.
    """
    headers = _cache_headers(content, expires_at)
    if request.headers.get("if-none-match") == headers["ETag"]:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=content, media_type=media_type, headers=headers)


@router.get(
    "/{anime_id}/chapter/{chapter}",
    response_model=ChapterPagesResponse,
    summary="Open a chapter — resolves MangaDex pages, dispatches colorization for cache misses",
)
@limiter.limit(get_settings().rate_limit_per_user, key_func=user_or_ip_key, override_defaults=False)
async def get_chapter_pages(
    request: Request,
    anime_id: str,
    chapter: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> ChapterPagesResponse:
    """Real implementation of Architecture.md §3's request lifecycle (T=0 -> T=3.1s).

    Args:
        request:  Injected by slowapi's per-user rate-limit decorator (P10.7).
        anime_id: ``anime_metadata.id`` — what `/read/[id]/[chapter]` navigates on.
        chapter:  Chapter label as MangaDex reports it (e.g. ``"5"``).
        user_id:  Resolved from the caller's JWT.
        db:       Injected async session.

    Returns:
        Every page's B&W/colorized URLs and whether colorization is done.
    """
    anime = await _load_mapped_anime(db, anime_id)
    manga_id = anime.external_id
    assert manga_id is not None  # guaranteed by _load_mapped_anime

    async with MangaDexClient() as client:
        feed, entry = await _resolve_chapter(client, manga_id, chapter)
        direct_urls = await _direct_page_urls(client, entry.chapter_id)

    reading_status = await _upsert_reading_status(db, user_id, manga_id, chapter)
    await db.commit()

    dna_version = await _dna_version(db, anime_id)
    cache = CacheManager()
    priority_router = PriorityRouter()
    pages: list[ChapterPage] = []

    for index in range(entry.page_count):
        page_label = str(index)
        colorized = await cache.exists_colorized_page(manga_id, chapter, page_label)
        bw_url = _bw_url(anime_id, chapter, index, entry.chapter_id, manga_id)
        bw_direct_url = direct_urls[index] if index < len(direct_urls) else None

        if colorized:
            pages.append(
                ChapterPage(
                    index=index,
                    status="colorized",
                    bw_url=bw_url,
                    bw_direct_url=bw_direct_url,
                    colorized_url=_colorized_url(anime_id, chapter, index, manga_id, dna_version),
                )
            )
            continue

        priority_router.dispatch(
            anime_id=anime_id,
            manga_id=manga_id,
            chapter_id=entry.chapter_id,
            chapter=chapter,
            page=page_label,
            page_index=index,
            reading_status=reading_status,
            requesting_user_id=user_id,
        )
        pages.append(
            ChapterPage(
                index=index,
                status="colorizing",
                bw_url=bw_url,
                bw_direct_url=bw_direct_url,
                colorized_url=None,
            )
        )

    prev_chapter, next_chapter = _adjacent_chapters(feed, chapter)

    lookahead_result = None
    try:
        current_chapter_num = int(entry.chapter_num)
    except ValueError:
        current_chapter_num = None
    if current_chapter_num is not None:
        lookahead_result = await LookaheadEngine().trigger(
            db,
            anime_id=anime_id,
            manga_id=manga_id,
            reading_status=reading_status,
            current_chapter_num=current_chapter_num,
            available_chapters=_as_upcoming_chapters(feed),
        )

    next_entry = next((c for c in feed if c.chapter_num == next_chapter), None)
    next_ready = await _next_chapter_ready(cache, manga_id, next_entry)

    logger.info(
        "chapter_opened",
        anime_id=anime_id,
        chapter=chapter,
        user_id=user_id,
        page_count=entry.page_count,
        dispatched=sum(1 for p in pages if p.status == "colorizing"),
        lookahead_dispatched=lookahead_result.dispatched if lookahead_result else [],
    )
    return ChapterPagesResponse(
        chapter_id=entry.chapter_id,
        pages=pages,
        prev_chapter=prev_chapter,
        next_chapter=next_chapter,
        next_chapter_ready=next_ready,
    )


@router.get(
    "/{anime_id}/chapter/{chapter}/page/{index}/image",
    summary="Stream one page's B&W or colorized image bytes",
)
# Deliberately NOT on the per-user 60/min tier (P10.7): a single chapter
# open already fans out into one image request per page (plus lookahead
# pre-fetching further chapters), so a real reading session can easily
# exceed 60 in a minute without abuse — this is high-frequency-by-design
# streaming, not a navigational action. Stays on the per-IP backstop alone.
async def get_page_image(
    request: Request,
    anime_id: str,
    chapter: str,
    index: int,
    variant: Literal["bw", "colorized"] = "bw",
    chapter_id: str | None = None,
    manga_id: str | None = None,
    _auth: None = Depends(allow_signed_url_or_jwt),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve raw image bytes for one page — what `<img src>` actually points at.

    Args:
        request:     Read for `If-None-Match` (Step B's 304 path) and for the
                     signature's own expiry, which caps the cache lifetime.
        anime_id:    ``anime_metadata.id``.
        chapter:     Chapter label.
        index:       0-based page index.
        variant:     ``"bw"`` (default) or ``"colorized"``.
        chapter_id:  MangaDex chapter UUID, if already known (the
                     chapter-open response includes it in every `bw_url` it
                     builds) — skips a redundant `get_chapter_feed` call.
                     Resolved the slow way if omitted (e.g. a direct hit).
        manga_id:    ``anime_metadata.external_id``, when the signed URL
                     already carries it (Step B) — skips this route's only
                     Postgres query. Ignored unless the signature covered it.
        _auth:       Auth gate only — a valid URL signature or a Bearer JWT.
        db:          Injected async session.

    Returns:
        Raw image bytes with cache headers, or 304 if the caller's ETag matches.

    Raises:
        HTTPException 404: Unknown mapping/chapter, or `variant="colorized"`
                            before colorization has finished.
    """
    # Step B: on a signed URL the manifest already resolved and vouched for
    # `manga_id`, so the per-image `_load_mapped_anime` query is pure waste —
    # it ran once per page (37x on the benchmarked chapter) to re-derive a
    # value the signature guarantees. Only trusted when the request really is
    # signed; the header-auth path still resolves it from the database.
    signed = is_signed(request.query_params)
    if signed and manga_id:
        resolved_manga_id = manga_id
    else:
        anime = await _load_mapped_anime(db, anime_id)
        assert anime.external_id is not None  # guaranteed by _load_mapped_anime
        resolved_manga_id = anime.external_id

    settings = get_settings()
    expires_at: int | None = None
    if signed and settings.enable_image_cache_headers:
        raw_exp = request.query_params.get("exp")
        expires_at = int(raw_exp) if raw_exp and raw_exp.isdigit() else None

    page_label = str(index)

    if variant == "colorized":
        data = await CacheManager().get_colorized_page(resolved_manga_id, chapter, page_label)
        if data is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not colorized yet.")
        return _image_response(data, "image/webp", request, expires_at)

    resolved_chapter_id = chapter_id
    if resolved_chapter_id is None:
        async with MangaDexClient() as client:
            _feed, entry = await _resolve_chapter(client, resolved_manga_id, chapter)
        resolved_chapter_id = entry.chapter_id

    # data_saver=True — the reader displays this immediately (unlike the
    # Celery colorization task's own separate full-res fetch, which needs
    # maximum source detail); MangaDex's reduced-size variant is a fraction
    # of the bytes and still fully readable, cutting real-world first-view
    # page latency measured at 1.6-4.3s per page down substantially.
    page = await BWProxyCache().get_or_fetch(resolved_chapter_id, index, data_saver=True)
    return _image_response(page.content, page.content_type, request, expires_at)


@router.get(
    "/{anime_id}/progress",
    response_model=ReadingProgress,
    summary="Restore the caller's saved chapter/page/reading-mode for this manga",
)
@limiter.limit(get_settings().rate_limit_per_user, key_func=user_or_ip_key, override_defaults=False)
async def get_progress(
    request: Request,
    anime_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> ReadingProgress:
    """Read the caller's `reading_status` row for *anime_id*, if any (P8.9's restore half).

    Args:
        request:  Injected by slowapi's per-user rate-limit decorator (P10.7).
        anime_id: ``anime_metadata.id``.
        user_id:  Resolved from the caller's JWT.
        db:       Injected async session.

    Returns:
        A :class:`ReadingProgress` with `chapter`/`page` `None` if the
        caller has never opened this manga before.
    """
    anime = await _load_mapped_anime(db, anime_id)
    stmt = select(ReadingStatus).where(
        ReadingStatus.user_id == user_id, ReadingStatus.manga_id == anime.external_id
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return ReadingProgress()
    return ReadingProgress(
        chapter=row.current_chapter, page=row.current_page, colorization_mode=row.colorization_mode  # type: ignore[arg-type]
    )


@router.patch(
    "/{anime_id}/progress",
    response_model=ReadingProgress,
    summary="Save the caller's exact chapter/page, and optionally their reading mode",
)
@limiter.limit(get_settings().rate_limit_per_user, key_func=user_or_ip_key, override_defaults=False)
async def update_progress(
    request: Request,
    anime_id: str,
    body: ReadingProgressUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> ReadingProgress:
    """Persist the caller's current position (P8.9) and/or mode (P8.8).

    Args:
        request:  Injected by slowapi's per-user rate-limit decorator (P10.7).
        anime_id: ``anime_metadata.id``.
        body:     The chapter/page to save, and an optional mode change.
        user_id:  Resolved from the caller's JWT.
        db:       Injected async session.

    Returns:
        The saved :class:`ReadingProgress`.
    """
    anime = await _load_mapped_anime(db, anime_id)
    row = await _save_progress(
        db, user_id, anime.external_id, body.chapter, body.page, body.colorization_mode  # type: ignore[arg-type]
    )
    return ReadingProgress(
        chapter=row.current_chapter, page=row.current_page, colorization_mode=row.colorization_mode  # type: ignore[arg-type]
    )
