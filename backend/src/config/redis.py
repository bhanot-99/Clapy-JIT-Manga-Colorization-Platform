"""Async Redis connection pool and helpers.

Phase 1 P1.3.

Provides:
  - `get_redis_pool()` — returns the shared async connection pool.
  - `get_redis()`      — FastAPI dependency that yields a Redis client.
  - `init_redis()`     — startup: create pool + PING.
  - `close_redis()`    — shutdown: close pool.

Key patterns (Phase 6 will add higher-level wrappers):
  color:{manga_id}:{chapter}:{page}  → cached WebP bytes
  bw_proxy:{url_hash}               → cached B&W image bytes
  session:{user_id}                 → JWT refresh token
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

import redis.asyncio as aioredis
from redis.asyncio import Redis
from redis.asyncio.connection import ConnectionPool

from src.config.settings import get_settings

logger = logging.getLogger(__name__)

_settings = get_settings()

# Module-level pool — created once on startup.
_pool: ConnectionPool | None = None


def get_redis_pool() -> ConnectionPool:
    """Return the module-level connection pool.

    Raises RuntimeError if init_redis() has not been called yet.
    """
    if _pool is None:
        raise RuntimeError(
            "Redis pool is not initialised. " "Ensure init_redis() is called during app startup."
        )
    return _pool


async def get_redis() -> AsyncGenerator[Redis, None]:  # type: ignore[type-arg]
    """FastAPI dependency — yields a Redis client from the shared pool.

    Usage::

        @router.get("/example")
        async def example(redis: Redis = Depends(get_redis)):
            value = await redis.get("some:key")
    """
    client: Redis = aioredis.Redis(connection_pool=get_redis_pool())
    try:
        yield client
    finally:
        await client.aclose()


async def init_redis() -> None:
    """Create the connection pool and verify connectivity.

    Called from the FastAPI lifespan on startup.
    Raises redis.exceptions.ConnectionError if Redis is unreachable.
    """
    global _pool  # noqa: PLW0603

    _pool = ConnectionPool.from_url(
        _settings.redis_url,
        max_connections=_settings.redis_max_connections,
        decode_responses=False,  # keep bytes; callers decide encoding
    )

    # Smoke-test: ensure at least one connection works.
    client: Redis = aioredis.Redis(connection_pool=_pool)
    try:
        pong = await client.ping()
        if not pong:
            raise ConnectionError("Redis PING returned falsy response.")
        logger.info(
            "redis_connected",
            extra={
                "url": _settings.redis_url,
                "max_connections": _settings.redis_max_connections,
            },
        )
    finally:
        await client.aclose()


async def close_redis() -> None:
    """Disconnect all Redis connections on app shutdown."""
    global _pool  # noqa: PLW0603
    if _pool is not None:
        await _pool.aclose()
        _pool = None
        logger.info("redis_pool_closed")
