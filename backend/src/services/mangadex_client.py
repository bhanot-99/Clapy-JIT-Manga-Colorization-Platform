"""src/services/mangadex_client.py

Purpose: MangaDexClient — fetches B&W manga page images from the MangaDex
         API (PRD F-4.2). Two-step flow per MangaDex's own API design:
           1. GET /at-home/server/{chapterId} — resolve the CDN base URL,
              chapter content hash, and ordered page filenames.
           2. GET {baseUrl}/data/{hash}/{filename} — fetch the actual page
              image bytes from that CDN node.

         Wraps all HTTP calls in the project's retry decorator and circuit
         breaker (rules.md §2.4, §2.5, A13), rate-limited to the configured
         per-minute quota (default 60/min per PRD F-4.9). Sets a
         descriptive User-Agent per Architecture.md §10 ("MangaDex:
         User-Agent set; respect robots.txt").
PRD: F-4.2
Phase: P4.11
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from src.config.settings import get_settings
from src.utils.circuit_breaker import CircuitBreaker
from src.utils.exceptions import (
    ExternalAPIError,
    RateLimitError,
    ServiceError,
    ValidationError,
)
from src.utils.retry import retry_with_backoff

logger = structlog.get_logger()

_mangadex_circuit_breaker = CircuitBreaker(
    name="mangadex",
    failure_threshold=3,
    window_seconds=60.0,
    recovery_timeout=300.0,
    expected_exceptions=(ExternalAPIError, httpx.HTTPError),
)


@dataclass(frozen=True)
class AtHomeServer:
    """Resolved MangaDex @Home CDN node for one chapter.

    Attributes:
        base_url:              CDN base URL for this session.
        chapter_hash:           Content hash identifying this chapter's assets.
        page_filenames:         Ordered full-quality page filenames.
        data_saver_filenames:   Ordered reduced-size ("data saver") filenames.
    """

    base_url: str
    chapter_hash: str
    page_filenames: list[str]
    data_saver_filenames: list[str]

    @property
    def page_count(self) -> int:
        return len(self.page_filenames)


@dataclass(frozen=True)
class ChapterFeedEntry:
    """One chapter in a manga's feed, as needed to resolve a reader-facing
    chapter label to what `get_at_home_server`/`fetch_page` actually need.

    Attributes:
        chapter_id:  MangaDex chapter UUID.
        chapter_num: Chapter number as MangaDex reports it — kept as a
                     string since chapters are often non-integer (e.g. "10.5").
        page_count:  Total pages in this chapter.
    """

    chapter_id: str
    chapter_num: str
    page_count: int


def readable_chapter_count(feed: list[ChapterFeedEntry]) -> int:
    """Count distinct chapter numbers in *feed* with at least one real
    MangaDex-hosted page.

    MangaDex commonly lists more than one entry for the same chapter
    number (different scanlation groups, or an official release that's an
    external link with ``page_count == 0``); a chapter only counts as
    readable if the best of its duplicates has real pages. Mirrors the
    richest-duplicate-wins logic `routers/reader.py`'s `_resolve_chapter`
    already uses to resolve a single chapter — this applies the same rule
    across a whole feed instead of one chapter, so catalog/detail can tell
    a genuinely licensed-only title (every chapter's best duplicate is
    still 0 pages) from one with real chapters to read.
    """
    best_page_count: dict[str, int] = {}
    for entry in feed:
        best_page_count[entry.chapter_num] = max(
            best_page_count.get(entry.chapter_num, 0), entry.page_count
        )
    return sum(1 for count in best_page_count.values() if count > 0)


def first_readable_chapter(feed: list[ChapterFeedEntry]) -> str | None:
    """Return the chapter_num of the earliest chapter in *feed* with at
    least one real MangaDex-hosted page, or ``None`` if every chapter is
    licensed-only.

    Browse's "Start reading" link previously hardcoded chapter "1", which
    404'd whenever a title's readable run doesn't start there (an unreadable
    prologue numbered "0", or early chapters licensed-only while later ones
    are hosted). Relies on *feed* already being ascending by chapter number
    (``order[chapter]: asc``, `_do_get_chapter_feed`) plus dict insertion
    order to find the first one without re-parsing chapter labels as numbers.
    """
    best_page_count: dict[str, int] = {}
    for entry in feed:
        best_page_count[entry.chapter_num] = max(
            best_page_count.get(entry.chapter_num, 0), entry.page_count
        )
    for chapter_num, count in best_page_count.items():
        if count > 0:
            return chapter_num
    return None


@dataclass(frozen=True)
class MangaListEntry:
    """One manga as returned by MangaDex's catalog list/detail endpoints
    (Phase 9 — real Browse/detail, as opposed to `ChapterFeedEntry`'s
    per-chapter reader concern).

    Attributes:
        external_id:   MangaDex manga UUID (``anime_metadata.external_id``).
        title:         Best-available localized title (English preferred).
        synopsis:      Best-available localized description, if any.
        status:        MangaDex's own status string — "ongoing", "completed",
                       "hiatus", or "cancelled".
        cover_url:      Full CDN URL of the cover image, if a cover_art
                       relationship was embedded (``includes[]=cover_art``).
        mal_id:        MyAnimeList numeric id, if MangaDex's `links`
                       attribute happens to include one.
    """

    external_id: str
    title: str
    synopsis: str | None
    status: str
    cover_url: str | None
    mal_id: int | None


def _pick_locale(localized: dict[str, str] | None) -> str | None:
    """Pick "en" if present, else the first available value, else None."""
    if not localized:
        return None
    if "en" in localized:
        return localized["en"]
    return next(iter(localized.values()), None)


def _parse_manga_list_entry(item: dict[str, Any]) -> MangaListEntry:
    """Adapt one raw MangaDex `/manga` list/detail item into a `MangaListEntry`."""
    attrs = item.get("attributes", {})
    cover_url: str | None = None
    for rel in item.get("relationships", []):
        if rel.get("type") == "cover_art":
            file_name = rel.get("attributes", {}).get("fileName")
            if file_name:
                cover_url = f"https://uploads.mangadex.org/covers/{item['id']}/{file_name}.512.jpg"
            break

    mal_id_raw = (attrs.get("links") or {}).get("mal")
    mal_id = int(mal_id_raw) if mal_id_raw and str(mal_id_raw).isdigit() else None

    return MangaListEntry(
        external_id=item["id"],
        title=_pick_locale(attrs.get("title")) or "Untitled",
        synopsis=_pick_locale(attrs.get("description")),
        status=attrs.get("status", "ongoing"),
        cover_url=cover_url,
        mal_id=mal_id,
    )


@dataclass(frozen=True)
class PageFetchResult:
    """One fetched B&W page.

    Attributes:
        chapter_id:   MangaDex chapter UUID.
        page_index:   0-based page index within the chapter.
        content:      Raw image bytes.
        content_type: MIME type reported by the CDN (e.g. ``"image/jpeg"``).
        data_saver:   Whether the reduced-size variant was fetched.
    """

    chapter_id: str
    page_index: int
    content: bytes
    content_type: str
    data_saver: bool


class _MinuteRateLimiter:
    """In-process, single-minute-window request counter (not distributed).

    Args:
        limit_per_minute: Maximum allowed requests per rolling minute bucket.
    """

    def __init__(self, limit_per_minute: int) -> None:
        self._limit = limit_per_minute
        self._count = 0
        self._bucket = self._current_bucket()

    @staticmethod
    def _current_bucket() -> int:
        return int(time.time() // 60)

    def check_and_increment(self) -> None:
        """Increment the counter, raising RateLimitError if quota exceeded.

        Raises:
            RateLimitError: If this minute's request count has reached the limit.
        """
        bucket = self._current_bucket()
        if bucket != self._bucket:
            self._count = 0
            self._bucket = bucket

        if self._count >= self._limit:
            raise RateLimitError(
                f"MangaDex per-minute quota of {self._limit} requests exhausted.",
                detail={"limit_per_minute": self._limit},
            )
        self._count += 1


class MangaDexClient:
    """Async HTTP client for fetching B&W manga pages from MangaDex.

    Args:
        base_url:          MangaDex API base URL. Defaults to
                           ``settings.mangadex_base_url``.
        rate_limit_per_min: Max requests per minute. Defaults to
                           ``settings.mangadex_rate_limit_per_min``.
        request_timeout:    HTTP timeout in seconds. Defaults to 30.
        transport:           Optional ``httpx.AsyncBaseTransport`` override —
                           tests inject ``httpx.MockTransport`` so no real
                           network call is made. Production code leaves
                           this ``None``.

    Example::

        async with MangaDexClient() as client:
            page = await client.fetch_page(chapter_id="...", page_index=0)
    """

    def __init__(
        self,
        base_url: str | None = None,
        rate_limit_per_min: int | None = None,
        request_timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = (base_url or settings.mangadex_base_url).rstrip("/")
        self._rate_limiter = _MinuteRateLimiter(
            rate_limit_per_min
            if rate_limit_per_min is not None
            else settings.mangadex_rate_limit_per_min
        )
        self._timeout = request_timeout
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> MangaDexClient:
        """Open the underlying HTTP client session.

        Returns:
            self
        """
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            transport=self._transport,
            headers={
                "User-Agent": "NeuralPalette/2.0 (github.com/bhanot-99/Clapy-JIT-Manga-Colorization-Platform)",
                "Accept": "application/json",
            },
        )
        logger.debug("mangadex_client_opened", base_url=self._base_url)
        return self

    async def __aexit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        """Close the underlying HTTP client session."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None
            logger.debug("mangadex_client_closed")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_at_home_server(self, chapter_id: str) -> AtHomeServer:
        """Resolve the @Home CDN node and page manifest for one chapter.

        Args:
            chapter_id: MangaDex chapter UUID.

        Returns:
            An :class:`AtHomeServer`.

        Raises:
            ValidationError:  If *chapter_id* is empty.
            RateLimitError:   If the per-minute quota is exhausted.
            ExternalAPIError: If MangaDex returns a non-200 response.
            ServiceError:     If the response is missing expected fields.
        """
        if not chapter_id or not chapter_id.strip():
            raise ValidationError("chapter_id must not be empty")

        self._rate_limiter.check_and_increment()
        logger.info("mangadex_at_home_fetch_started", chapter_id=chapter_id)
        return await self._at_home_with_retry(chapter_id)

    async def fetch_page(
        self,
        chapter_id: str,
        page_index: int,
        data_saver: bool = False,
    ) -> PageFetchResult:
        """Fetch one page's B&W image bytes.

        Args:
            chapter_id:  MangaDex chapter UUID.
            page_index:  0-based page index within the chapter.
            data_saver:  If True, fetch the reduced-size variant.

        Returns:
            A :class:`PageFetchResult`.

        Raises:
            ValidationError:  If *chapter_id* is empty, *page_index* < 0, or
                               *page_index* is out of range for the chapter.
            RateLimitError:   If the per-minute quota is exhausted.
            ExternalAPIError: If MangaDex returns a non-200 response.
        """
        if page_index < 0:
            raise ValidationError(
                f"page_index must be >= 0, got {page_index}",
                detail={"page_index": page_index},
            )

        server = await self.get_at_home_server(chapter_id)
        filenames = server.data_saver_filenames if data_saver else server.page_filenames
        if page_index >= len(filenames):
            raise ValidationError(
                f"page_index {page_index} out of range " f"(chapter has {len(filenames)} pages)",
                detail={"page_index": page_index, "page_count": len(filenames)},
            )

        self._rate_limiter.check_and_increment()
        return await self._fetch_page_with_retry(
            chapter_id, page_index, server, filenames[page_index], data_saver
        )

    async def get_chapter_feed(
        self, manga_id: str, translated_language: str = "en"
    ) -> list[ChapterFeedEntry]:
        """Resolve a manga's chapter list — "chapter label -> chapter_id +
        page_count" — the lookup `get_at_home_server`/`fetch_page` need but
        have no way to resolve on their own (flagged as a gap in
        `LookaheadEngine`'s P5.4 docstring, closed here for Phase 8).

        Args:
            manga_id:            MangaDex manga UUID (``anime_metadata.external_id``).
            translated_language:  MangaDex language filter. Defaults to English.

        Returns:
            Chapters ordered ascending by chapter number.

        Raises:
            ValidationError:  If *manga_id* is empty.
            RateLimitError:   If the per-minute quota is exhausted.
            ExternalAPIError: If MangaDex returns a non-200 response.
        """
        if not manga_id or not manga_id.strip():
            raise ValidationError("manga_id must not be empty")

        self._rate_limiter.check_and_increment()
        logger.info("mangadex_chapter_feed_fetch_started", manga_id=manga_id)
        return await self._chapter_feed_with_retry(manga_id, translated_language)

    async def get_popular(self, limit: int = 50, query: str | None = None) -> list[MangaListEntry]:
        """Real MangaDex catalog listing — Browse (P9.5, F-5.6).

        Ordered by follower count (MangaDex's own closest proxy for
        "popular"/"trending"); falls back to a title search when *query*
        is given. Unlike `get_chapter_feed`, this needs no local
        `anime_metadata` row to exist — it's a pure MangaDex catalog read.

        Args:
            limit:  Max results (MangaDex caps at 100 per page).
            query:  Optional title search string.

        Returns:
            Up to *limit* :class:`MangaListEntry`.

        Raises:
            RateLimitError:   If the per-minute quota is exhausted.
            ExternalAPIError: If MangaDex returns a non-200 response.
        """
        self._rate_limiter.check_and_increment()
        logger.info("mangadex_popular_fetch_started", limit=limit, query=query)
        return await self._popular_with_retry(limit, query)

    async def get_manga_by_id(self, external_id: str) -> MangaListEntry:
        """Fetch one manga's catalog metadata by its MangaDex UUID (detail page, P9.5).

        Args:
            external_id: MangaDex manga UUID.

        Returns:
            A :class:`MangaListEntry`.

        Raises:
            ValidationError:  If *external_id* is empty.
            RateLimitError:   If the per-minute quota is exhausted.
            ExternalAPIError: If MangaDex returns a non-200 response.
        """
        if not external_id or not external_id.strip():
            raise ValidationError("external_id must not be empty")

        self._rate_limiter.check_and_increment()
        logger.info("mangadex_manga_detail_fetch_started", external_id=external_id)
        return await self._manga_detail_with_retry(external_id)

    # ------------------------------------------------------------------
    # Private: retry-decorated network calls
    # ------------------------------------------------------------------

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=60.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
    )
    async def _chapter_feed_with_retry(
        self, manga_id: str, translated_language: str
    ) -> list[ChapterFeedEntry]:
        async with _mangadex_circuit_breaker:
            return await self._do_get_chapter_feed(manga_id, translated_language)

    async def _do_get_chapter_feed(
        self, manga_id: str, translated_language: str
    ) -> list[ChapterFeedEntry]:
        """Execute the actual chapter-feed HTTP request.

        Args:
            manga_id:            MangaDex manga UUID.
            translated_language:  MangaDex language filter.

        Returns:
            Chapters ordered ascending by chapter number.

        Raises:
            ExternalAPIError: On HTTP errors or non-200 status.
        """
        if self._client is None:
            raise ServiceError(
                "MangaDexClient must be used as an async context manager "
                "(async with MangaDexClient() as client: ...)"
            )

        url = f"{self._base_url}/manga/{manga_id}/feed"
        params: dict[str, str | int] = {
            "translatedLanguage[]": translated_language,
            "order[chapter]": "asc",
            "limit": 100,
        }
        try:
            response = await self._client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise ExternalAPIError(
                f"MangaDex request timed out after {self._timeout} s",
                detail={"url": url},
            ) from exc
        except httpx.HTTPError as exc:
            raise ExternalAPIError(f"MangaDex HTTP error: {exc}", detail={"url": url}) from exc

        if response.status_code == 429:
            raise RateLimitError(
                "MangaDex API returned 429 — backing off",
                status_code=429,
                detail={"url": url},
            )
        if response.status_code >= 400:
            raise ExternalAPIError(
                f"MangaDex returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url, "body": response.text[:500]},
            )

        try:
            data: dict[str, Any] = response.json()
        except Exception as exc:
            raise ExternalAPIError(
                "MangaDex response is not valid JSON",
                detail={"url": url},
            ) from exc

        entries = []
        for item in data.get("data", []):
            attrs = item.get("attributes", {})
            chapter_num = attrs.get("chapter")
            pages = attrs.get("pages")
            if chapter_num is None or pages is None:
                continue
            entries.append(
                ChapterFeedEntry(
                    chapter_id=item["id"],
                    chapter_num=str(chapter_num),
                    page_count=int(pages),
                )
            )
        logger.info(
            "mangadex_chapter_feed_fetch_completed", manga_id=manga_id, chapter_count=len(entries)
        )
        return entries

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=60.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
    )
    async def _popular_with_retry(self, limit: int, query: str | None) -> list[MangaListEntry]:
        async with _mangadex_circuit_breaker:
            return await self._do_get_popular(limit, query)

    async def _do_get_popular(self, limit: int, query: str | None) -> list[MangaListEntry]:
        """Execute the actual catalog-listing HTTP request.

        Raises:
            ExternalAPIError: On HTTP errors or non-200 status.
        """
        if self._client is None:
            raise ServiceError(
                "MangaDexClient must be used as an async context manager "
                "(async with MangaDexClient() as client: ...)"
            )

        url = f"{self._base_url}/manga"
        params: dict[str, str | int | list[str]] = {
            "limit": limit,
            "includes[]": ["cover_art"],
            "contentRating[]": ["safe", "suggestive"],
            "hasAvailableChapters": "true",
        }
        if query:
            params["title"] = query
        else:
            params["order[followedCount]"] = "desc"

        try:
            response = await self._client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise ExternalAPIError(
                f"MangaDex request timed out after {self._timeout} s", detail={"url": url}
            ) from exc
        except httpx.HTTPError as exc:
            raise ExternalAPIError(f"MangaDex HTTP error: {exc}", detail={"url": url}) from exc

        if response.status_code == 429:
            raise RateLimitError(
                "MangaDex API returned 429 — backing off", status_code=429, detail={"url": url}
            )
        if response.status_code >= 400:
            raise ExternalAPIError(
                f"MangaDex returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url, "body": response.text[:500]},
            )

        try:
            data: dict[str, Any] = response.json()
        except Exception as exc:
            raise ExternalAPIError(
                "MangaDex response is not valid JSON", detail={"url": url}
            ) from exc

        entries = [_parse_manga_list_entry(item) for item in data.get("data", [])]
        logger.info("mangadex_popular_fetch_completed", count=len(entries))
        return entries

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=60.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
    )
    async def _manga_detail_with_retry(self, external_id: str) -> MangaListEntry:
        async with _mangadex_circuit_breaker:
            return await self._do_get_manga_detail(external_id)

    async def _do_get_manga_detail(self, external_id: str) -> MangaListEntry:
        """Execute the actual single-manga detail HTTP request.

        Raises:
            ExternalAPIError: On HTTP errors or non-200 status, including a
                               404 for an unknown manga id.
        """
        if self._client is None:
            raise ServiceError(
                "MangaDexClient must be used as an async context manager "
                "(async with MangaDexClient() as client: ...)"
            )

        url = f"{self._base_url}/manga/{external_id}"
        params = {"includes[]": ["cover_art"]}
        try:
            response = await self._client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise ExternalAPIError(
                f"MangaDex request timed out after {self._timeout} s", detail={"url": url}
            ) from exc
        except httpx.HTTPError as exc:
            raise ExternalAPIError(f"MangaDex HTTP error: {exc}", detail={"url": url}) from exc

        if response.status_code == 429:
            raise RateLimitError(
                "MangaDex API returned 429 — backing off", status_code=429, detail={"url": url}
            )
        if response.status_code >= 400:
            raise ExternalAPIError(
                f"MangaDex returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url, "body": response.text[:500]},
            )

        try:
            data = response.json()
        except Exception as exc:
            raise ExternalAPIError(
                "MangaDex response is not valid JSON", detail={"url": url}
            ) from exc

        item = data.get("data")
        if not item:
            raise ExternalAPIError(
                "MangaDex manga detail response missing 'data'", detail={"url": url}
            )
        return _parse_manga_list_entry(item)

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=60.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
    )
    async def _at_home_with_retry(self, chapter_id: str) -> AtHomeServer:
        async with _mangadex_circuit_breaker:
            return await self._do_get_at_home_server(chapter_id)

    async def _do_get_at_home_server(self, chapter_id: str) -> AtHomeServer:
        """Execute the actual @Home server-resolution HTTP request.

        Args:
            chapter_id: MangaDex chapter UUID.

        Returns:
            An :class:`AtHomeServer`.

        Raises:
            ExternalAPIError: On HTTP errors or non-200 status.
            ServiceError:     If the JSON response lacks expected fields.
        """
        if self._client is None:
            raise ServiceError(
                "MangaDexClient must be used as an async context manager "
                "(async with MangaDexClient() as client: ...)"
            )

        url = f"{self._base_url}/at-home/server/{chapter_id}"
        try:
            response = await self._client.get(url)
        except httpx.TimeoutException as exc:
            raise ExternalAPIError(
                f"MangaDex request timed out after {self._timeout} s",
                detail={"url": url},
            ) from exc
        except httpx.HTTPError as exc:
            raise ExternalAPIError(f"MangaDex HTTP error: {exc}", detail={"url": url}) from exc

        if response.status_code == 429:
            raise RateLimitError(
                "MangaDex API returned 429 — backing off",
                status_code=429,
                detail={"url": url},
            )
        if response.status_code >= 400:
            raise ExternalAPIError(
                f"MangaDex returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url, "body": response.text[:500]},
            )

        try:
            data: dict[str, Any] = response.json()
        except Exception as exc:
            raise ExternalAPIError(
                "MangaDex response is not valid JSON",
                detail={"url": url},
            ) from exc

        base_url = data.get("baseUrl")
        chapter = data.get("chapter", {})
        chapter_hash = chapter.get("hash")
        if not base_url or not chapter_hash:
            raise ServiceError(
                "MangaDex @Home response missing baseUrl/chapter.hash",
                detail={"url": url, "response_keys": list(data.keys())},
            )

        result = AtHomeServer(
            base_url=base_url,
            chapter_hash=chapter_hash,
            page_filenames=chapter.get("data", []),
            data_saver_filenames=chapter.get("dataSaver", []),
        )
        logger.info(
            "mangadex_at_home_fetch_completed",
            chapter_id=chapter_id,
            page_count=result.page_count,
        )
        return result

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=60.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
    )
    async def _fetch_page_with_retry(
        self,
        chapter_id: str,
        page_index: int,
        server: AtHomeServer,
        filename: str,
        data_saver: bool,
    ) -> PageFetchResult:
        async with _mangadex_circuit_breaker:
            return await self._do_fetch_page(chapter_id, page_index, server, filename, data_saver)

    async def _do_fetch_page(
        self,
        chapter_id: str,
        page_index: int,
        server: AtHomeServer,
        filename: str,
        data_saver: bool,
    ) -> PageFetchResult:
        """Execute the actual page-image HTTP request against the CDN node.

        Args:
            chapter_id:  MangaDex chapter UUID (carried through for the result).
            page_index:  0-based page index (carried through for the result).
            server:       The resolved @Home server.
            filename:     Target page filename.
            data_saver:   Whether this is the reduced-size variant.

        Returns:
            A :class:`PageFetchResult`.

        Raises:
            ExternalAPIError: On HTTP errors or non-200 status.
        """
        if self._client is None:
            raise ServiceError("MangaDexClient not opened; use async context manager.")

        quality_segment = "data-saver" if data_saver else "data"
        url = f"{server.base_url}/{quality_segment}/{server.chapter_hash}/{filename}"

        try:
            response = await self._client.get(url)
        except httpx.TimeoutException as exc:
            raise ExternalAPIError(
                f"MangaDex page request timed out after {self._timeout} s",
                detail={"url": url},
            ) from exc
        except httpx.HTTPError as exc:
            raise ExternalAPIError(f"MangaDex page HTTP error: {exc}", detail={"url": url}) from exc

        if response.status_code == 429:
            raise RateLimitError(
                "MangaDex CDN returned 429 — backing off",
                status_code=429,
                detail={"url": url},
            )
        if response.status_code >= 400:
            raise ExternalAPIError(
                f"MangaDex CDN returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url},
            )

        result = PageFetchResult(
            chapter_id=chapter_id,
            page_index=page_index,
            content=response.content,
            content_type=response.headers.get("content-type", "image/jpeg"),
            data_saver=data_saver,
        )
        logger.info(
            "mangadex_page_fetched",
            chapter_id=chapter_id,
            page_index=page_index,
            size_bytes=len(result.content),
            data_saver=data_saver,
        )
        return result
