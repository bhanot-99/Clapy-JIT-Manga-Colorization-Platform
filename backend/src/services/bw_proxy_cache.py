"""src/services/bw_proxy_cache.py

Purpose: BWProxyCache — cache-aside proxy for raw B&W manga page bytes
         fetched from MangaDex (PRD F-4.2), protecting MangaDex from
         rate-limit bans (Architecture.md §10) by serving repeat requests
         out of a fast Redis hot cache backed by a durable S3 store, only
         falling through to a real ``MangaDexClient`` fetch on a full miss.
         Lookup order: Redis -> S3 -> MangaDex origin, writing through to
         both stores on an origin fetch.

         CloudFront (named alongside S3 in phases.md's "6.2" title) is CDN
         edge configuration that sits in front of the S3 bucket — it has
         no Python API and isn't application code, so it's out of scope
         here; this class is the S3-side half of that pair.

         Any S3 read/write failure is treated as fail-open (Architecture.md
         principle #5): a miss just falls through to the next tier rather
         than raising, since the B&W proxy is a performance/rate-limit
         optimization, not a correctness dependency.
PRD: F-4.2
Phase: P6.2
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from typing import Any, cast

import boto3
import redis.asyncio as aioredis
import structlog
from botocore.exceptions import BotoCoreError, ClientError

from src.config.settings import get_settings
from src.services.mangadex_client import MangaDexClient
from src.utils.circuit_breaker import CircuitBreaker
from src.utils.exceptions import ExternalAPIError
from src.utils.metrics import record_cache_hit, record_cache_miss
from src.utils.retry import retry_with_backoff

logger = structlog.get_logger()

_KEY_PREFIX = "bw_proxy"
_CACHE_TYPE = "bw_proxy"

# Module-level breaker shared across instances, separate from S3Backup's
# ("s3") and MangaDexClient's own breaker — a failing LoRA backup or a
# failing MangaDex origin call must not trip this cache's breaker and
# vice versa.
_s3_bw_proxy_circuit_breaker = CircuitBreaker(
    name="s3-bw-proxy",
    failure_threshold=3,
    window_seconds=60.0,
    recovery_timeout=300.0,
    expected_exceptions=(ExternalAPIError,),
)

# Module-level singleton, lazily built on first use — boto3.client("s3")
# resolves credentials synchronously at construction time (including a
# ~2s EC2 instance-metadata-service check when no explicit key/secret is
# configured, since this doesn't run on EC2), which blocked the event
# loop for that long on *every* request when `BWProxyCache()` built a
# fresh client per instantiation. `get_page_image` instantiates a new
# `BWProxyCache()` per request (no caller reuses one), so this was paid
# on every single page fetch. `client_kwargs` is derived purely from
# settings, which don't change at runtime, so sharing one client across
# every `BWProxyCache` instance in the process is safe — same lazy-
# singleton precedent as `config/database.py`'s `get_engine()`.
_s3_client: Any = None


def _get_s3_client() -> Any:
    global _s3_client  # noqa: PLW0603
    if _s3_client is None:
        settings = get_settings()
        client_kwargs: dict[str, Any] = {"region_name": settings.s3_region}
        if settings.s3_access_key_id and settings.s3_secret_access_key:
            client_kwargs["aws_access_key_id"] = settings.s3_access_key_id
            client_kwargs["aws_secret_access_key"] = settings.s3_secret_access_key
        if settings.s3_endpoint_url:
            client_kwargs["endpoint_url"] = settings.s3_endpoint_url
        _s3_client = boto3.client("s3", **client_kwargs)
    return _s3_client


@dataclass(frozen=True)
class BWPage:
    """One cached B&W page.

    Attributes:
        content:      Raw image bytes.
        content_type: MIME type (e.g. ``"image/jpeg"``).
    """

    content: bytes
    content_type: str


class BWProxyCache:
    """Cache-aside B&W page proxy: Redis (hot) -> S3 (durable) -> MangaDex (origin).

    Args:
        redis_url:    Redis connection URL. Defaults to ``settings.redis_url``.
        ttl_seconds:  Redis TTL. Defaults to ``settings.bw_proxy_ttl_seconds`` (30d).
        bucket:       S3 bucket. Defaults to ``settings.s3_bucket``.
        prefix:       S3 key prefix. Defaults to ``settings.s3_bw_proxy_prefix``.

    Example::

        cache = BWProxyCache()
        page = await cache.get_or_fetch(chapter_id="...", page_index=0)
    """

    def __init__(
        self,
        redis_url: str | None = None,
        ttl_seconds: int | None = None,
        bucket: str | None = None,
        prefix: str | None = None,
    ) -> None:
        settings = get_settings()
        self._redis_url = redis_url or settings.redis_url
        self._ttl_seconds = (
            ttl_seconds if ttl_seconds is not None else settings.bw_proxy_ttl_seconds
        )
        self._bucket = bucket or settings.s3_bucket
        self._prefix = (prefix or settings.s3_bw_proxy_prefix).strip("/")
        self._s3 = _get_s3_client()
        # No explicit key/secret is a *permanent* condition for this
        # deployment, not a transient blip — retrying it (2 attempts with
        # backoff, ~3.4s) on every cold cache miss before falling through
        # to MangaDex was pure wasted latency, since it can never succeed.
        # Skip the S3 tier outright rather than retry something that will
        # never come back on its own. Explicit key/secret being present is
        # treated as "the caller wants this to actually work" — errors from
        # a real, configured S3 still go through the normal retry path.
        self._s3_configured = bool(settings.s3_access_key_id and settings.s3_secret_access_key)

        self._log = logger.bind(service="BWProxyCache")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def build_key(chapter_id: str, page_index: int, data_saver: bool) -> str:
        """Build the cache key for one B&W page.

        Args:
            chapter_id:  MangaDex chapter UUID.
            page_index:  0-based page index within the chapter.
            data_saver:  Whether this is the reduced-size variant.

        Returns:
            ``"bw_proxy:{sha256-digest}"`` — a stable, filesystem/URL-safe key.
        """
        digest = hashlib.sha256(f"{chapter_id}:{page_index}:{data_saver}".encode()).hexdigest()[:32]
        return f"{_KEY_PREFIX}:{digest}"

    async def get_or_fetch(
        self,
        chapter_id: str,
        page_index: int,
        data_saver: bool = False,
    ) -> BWPage:
        """Return a B&W page's bytes, fetching from MangaDex only on a full miss.

        Args:
            chapter_id:  MangaDex chapter UUID.
            page_index:  0-based page index within the chapter.
            data_saver:  Whether to fetch the reduced-size variant on a miss.

        Returns:
            A :class:`BWPage`.

        Raises:
            ValidationError:  Propagated from ``MangaDexClient`` on bad input.
            ExternalAPIError: Propagated from ``MangaDexClient`` if the
                              origin fetch fails after retries.
        """
        key = self.build_key(chapter_id, page_index, data_saver)
        log = self._log.bind(chapter_id=chapter_id, page_index=page_index, key=key)

        cached = await self._get_from_redis(key)
        if cached is not None:
            record_cache_hit(_CACHE_TYPE)
            log.debug("bw_proxy_redis_hit")
            return cached
        record_cache_miss(_CACHE_TYPE)

        s3_key = f"{self._prefix}/{key}"
        cached = await self._get_from_s3(s3_key)
        if cached is not None:
            log.debug("bw_proxy_s3_hit")
            await self._set_redis(key, cached)
            return cached

        log.info("bw_proxy_origin_fetch")
        async with MangaDexClient() as client:
            fetched = await client.fetch_page(
                chapter_id=chapter_id, page_index=page_index, data_saver=data_saver
            )
        page = BWPage(content=fetched.content, content_type=fetched.content_type)

        await self._set_redis(key, page)
        await self._put_s3(s3_key, page)
        return page

    # ------------------------------------------------------------------
    # Private: Redis hot cache
    # ------------------------------------------------------------------

    def _redis_client(self) -> aioredis.Redis:
        return cast(
            "aioredis.Redis", aioredis.Redis.from_url(self._redis_url, decode_responses=False)
        )

    async def _get_from_redis(self, key: str) -> BWPage | None:
        client = self._redis_client()
        try:
            data = await client.hgetall(key)  # type: ignore[misc]  # redis-py stubs return Any
        finally:
            await client.aclose()
        if not data:
            return None
        content = data.get(b"content")
        if content is None:
            return None
        content_type_raw = data.get(b"content_type", b"image/jpeg")
        return BWPage(content=content, content_type=content_type_raw.decode("utf-8"))

    async def _set_redis(self, key: str, page: BWPage) -> None:
        client = self._redis_client()
        try:
            await client.hset(  # type: ignore[misc]  # redis-py stubs return Any
                key, mapping={"content": page.content, "content_type": page.content_type}
            )
            await client.expire(key, self._ttl_seconds)
        finally:
            await client.aclose()

    # ------------------------------------------------------------------
    # Private: S3 durable store
    # ------------------------------------------------------------------

    async def _get_from_s3(self, key: str) -> BWPage | None:
        """Best-effort S3 read — any failure is treated as a miss (fail-open)."""
        if not self._s3_configured:
            return None
        try:
            return await self._get_from_s3_with_retry(key)
        except ExternalAPIError:
            self._log.warning("bw_proxy_s3_get_failed", key=key)
            return None

    @retry_with_backoff(
        max_retries=2,
        base_delay=1.0,
        max_delay=10.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError,),
    )
    async def _get_from_s3_with_retry(self, key: str) -> BWPage | None:
        async with _s3_bw_proxy_circuit_breaker:
            return await asyncio.to_thread(self._do_get_s3, key)

    def _do_get_s3(self, key: str) -> BWPage | None:
        try:
            obj = self._s3.get_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"):
                return None
            raise ExternalAPIError(
                f"S3 get_object failed: {exc}",
                detail={"bucket": self._bucket, "key": key},
            ) from exc
        except BotoCoreError as exc:
            raise ExternalAPIError(
                f"S3 get_object failed: {exc}",
                detail={"bucket": self._bucket, "key": key},
            ) from exc

        content = obj["Body"].read()
        content_type = obj.get("ContentType", "image/jpeg")
        return BWPage(content=content, content_type=content_type)

    async def _put_s3(self, key: str, page: BWPage) -> None:
        """Best-effort S3 write — a failure is logged, never raised to the caller."""
        if not self._s3_configured:
            return
        try:
            await self._put_s3_with_retry(key, page)
        except ExternalAPIError:
            self._log.warning("bw_proxy_s3_put_failed", key=key)

    @retry_with_backoff(
        max_retries=2,
        base_delay=1.0,
        max_delay=10.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError,),
    )
    async def _put_s3_with_retry(self, key: str, page: BWPage) -> None:
        async with _s3_bw_proxy_circuit_breaker:
            await asyncio.to_thread(self._do_put_s3, key, page)

    def _do_put_s3(self, key: str, page: BWPage) -> None:
        try:
            self._s3.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=page.content,
                ContentType=page.content_type,
            )
        except (BotoCoreError, ClientError) as exc:
            raise ExternalAPIError(
                f"S3 put_object failed: {exc}",
                detail={"bucket": self._bucket, "key": key},
            ) from exc
