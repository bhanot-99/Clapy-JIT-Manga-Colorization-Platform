"""src/services/cache_manager.py

Purpose: CacheManager — owns the ``color:{manga_id}:{chapter}:{page}`` Redis
         key pattern for colorized-page WebP bytes (PRD F-4.1) and formalizes
         the SETEX write ``colorize_page`` (P5.2) previously did inline.
         Scoped to this one cache domain deliberately: Architecture.md §8
         lists other cache types (anime metadata, user progress) but
         nothing in this codebase writes or reads them yet, and adding
         unused methods for them now would be speculative (rules.md B14).
         B&W proxy caching got its own class (``bw_proxy_cache.py``, P6.2)
         since it layers Redis over a durable S3 store, unlike this
         Redis-only domain. Extend this class when a real caller needs
         another Redis-only domain.

         Uses a short-lived ``redis.asyncio.Redis.from_url(...)`` client per
         call rather than ``src/config/redis.py``'s shared pool, because
         that pool is only initialized by the FastAPI lifespan
         (``init_redis()``) and this class's primary caller is a Celery
         worker process, which never runs that lifespan.
PRD: F-4.1
Phase: P5.7, P6.1 (added ``invalidate_colorized_page`` + hit/miss metrics),
       P6.14 (added ``purge_manga`` for the admin cache-purge endpoint)
"""

from __future__ import annotations

from typing import cast

import redis.asyncio as aioredis
import structlog

from src.config.settings import get_settings
from src.utils.metrics import record_cache_hit, record_cache_miss

logger = structlog.get_logger()

_KEY_PREFIX = "color"
_CACHE_TYPE = "colorized_page"


class CacheManager:
    """Redis-backed cache for colorized page WebP bytes.

    Args:
        ttl_seconds: TTL applied on every ``set``. Defaults to
                     ``settings.color_cache_ttl_seconds`` (7 days).
        redis_url:    Redis connection URL. Defaults to ``settings.redis_url``.

    Example::

        cache = CacheManager()
        key = await cache.set_colorized_page("manga-1", "5", "1", webp_bytes)
        cached = await cache.get_colorized_page("manga-1", "5", "1")
    """

    def __init__(self, ttl_seconds: int | None = None, redis_url: str | None = None) -> None:
        settings = get_settings()
        self._ttl_seconds = (
            ttl_seconds if ttl_seconds is not None else settings.color_cache_ttl_seconds
        )
        self._redis_url = redis_url or settings.redis_url
        self._log = logger.bind(service="CacheManager")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def build_key(manga_id: str, chapter: str, page: str) -> str:
        """Build the cache key for one colorized page.

        Args:
            manga_id: MangaDex manga UUID.
            chapter:  Human-readable chapter label.
            page:     Human-readable page label.

        Returns:
            ``"color:{manga_id}:{chapter}:{page}"``.
        """
        return f"{_KEY_PREFIX}:{manga_id}:{chapter}:{page}"

    async def set_colorized_page(self, manga_id: str, chapter: str, page: str, data: bytes) -> str:
        """SETEX the colorized WebP bytes for one page.

        Args:
            manga_id: MangaDex manga UUID.
            chapter:  Human-readable chapter label.
            page:     Human-readable page label.
            data:     Encoded WebP bytes.

        Returns:
            The cache key written to.
        """
        key = self.build_key(manga_id, chapter, page)
        client = self._client()
        try:
            await client.setex(key, self._ttl_seconds, data)
        finally:
            await client.aclose()
        self._log.debug("cache_set", key=key, size_bytes=len(data), ttl_seconds=self._ttl_seconds)
        return key

    async def get_colorized_page(self, manga_id: str, chapter: str, page: str) -> bytes | None:
        """Fetch cached colorized WebP bytes for one page, if present.

        Args:
            manga_id: MangaDex manga UUID.
            chapter:  Human-readable chapter label.
            page:     Human-readable page label.

        Returns:
            The cached bytes, or ``None`` on a cache miss.
        """
        key = self.build_key(manga_id, chapter, page)
        client = self._client()
        try:
            value = await client.get(key)
        finally:
            await client.aclose()
        hit = value is not None
        if hit:
            record_cache_hit(_CACHE_TYPE)
        else:
            record_cache_miss(_CACHE_TYPE)
        self._log.debug("cache_get", key=key, hit=hit)
        return cast("bytes | None", value)

    async def exists_colorized_page(self, manga_id: str, chapter: str, page: str) -> bool:
        """Check whether a colorized page is already cached.

        Args:
            manga_id: MangaDex manga UUID.
            chapter:  Human-readable chapter label.
            page:     Human-readable page label.

        Returns:
            True if the key exists in Redis.
        """
        key = self.build_key(manga_id, chapter, page)
        client = self._client()
        try:
            count = await client.exists(key)
        finally:
            await client.aclose()
        return bool(count)

    async def invalidate_colorized_page(self, manga_id: str, chapter: str, page: str) -> bool:
        """Delete a cached colorized page (e.g. after a DNA re-extraction).

        Args:
            manga_id: MangaDex manga UUID.
            chapter:  Human-readable chapter label.
            page:     Human-readable page label.

        Returns:
            True if a key was actually deleted, False if it was already absent.
        """
        key = self.build_key(manga_id, chapter, page)
        client = self._client()
        try:
            deleted = await client.delete(key)
        finally:
            await client.aclose()
        self._log.info("cache_invalidated", key=key, existed=bool(deleted))
        return bool(deleted)

    async def purge_manga(self, manga_id: str, chapter: str | None = None) -> int:
        """Bulk-delete every cached colorized page for a manga (P6.14 admin purge).

        Uses non-blocking ``SCAN`` (never ``KEYS``, which blocks the Redis
        event loop) to enumerate matching keys before deleting them.

        Args:
            manga_id: MangaDex manga UUID.
            chapter:  If given, only purge this chapter's pages. If omitted,
                      purge every cached page for the whole manga.

        Returns:
            Number of keys deleted.
        """
        pattern = (
            f"{_KEY_PREFIX}:{manga_id}:{chapter}:*"
            if chapter is not None
            else f"{_KEY_PREFIX}:{manga_id}:*"
        )
        client = self._client()
        try:
            keys = [key async for key in client.scan_iter(match=pattern)]
            deleted = await client.delete(*keys) if keys else 0
        finally:
            await client.aclose()
        self._log.info(
            "cache_purged", manga_id=manga_id, chapter=chapter, pattern=pattern, deleted=deleted
        )
        return int(deleted)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _client(self) -> aioredis.Redis:
        """Construct a short-lived Redis client — see the module docstring."""
        return cast(
            "aioredis.Redis", aioredis.Redis.from_url(self._redis_url, decode_responses=False)
        )
