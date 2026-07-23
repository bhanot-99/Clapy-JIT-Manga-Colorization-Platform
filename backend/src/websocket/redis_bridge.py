"""src/websocket/redis_bridge.py

Purpose: Bridges a Celery worker process's finished colorization to a live
         browser WebSocket connection in a FastAPI process — the piece
         `ConnectionManager`'s own docstring (P6.3) flagged as "not yet
         wired": `colorize_page` runs in a separate OS process from the
         process holding `ConnectionManager`'s in-memory registry, so it
         has no direct way to call `connection_manager.send_to_user(...)`.
         Redis Pub/Sub is the answer CLAUDE.md's own "stateless API,
         Redis-is-the-only-shared-state" invariant already implies: the
         worker publishes to `ws:push:{user_id}`, and every FastAPI
         replica subscribes to `ws:push:*` and forwards to whichever of
         its own locally-connected sockets match.

         Publish side (`publish_page_colorized`) is called from
         `colorize_page` (a Celery worker process) — uses a short-lived
         client, same "worker never runs the FastAPI lifespan that owns
         config/redis.py's shared pool" reasoning as `CacheManager`.
         Subscribe side (`RedisWSBridge`) runs as a background task started
         in `main.py`'s lifespan, using the shared pool (P1.3) since it
         lives in the FastAPI process for the app's whole lifetime.
PRD: F-4.3
Phase: P8 (prerequisite)
"""

from __future__ import annotations

import asyncio
import contextlib

import redis.asyncio as aioredis
import structlog

from src.config.settings import get_settings
from src.schemas.websocket import PageColorizedEvent
from src.websocket.connection_manager import connection_manager

logger = structlog.get_logger()

_CHANNEL_PREFIX = "ws:push:"
_CHANNEL_PATTERN = f"{_CHANNEL_PREFIX}*"


def build_channel(user_id: str) -> str:
    """Build the Redis Pub/Sub channel name for one user's live pushes."""
    return f"{_CHANNEL_PREFIX}{user_id}"


async def publish_page_colorized(
    user_id: str, event: PageColorizedEvent, redis_url: str | None = None
) -> None:
    """Publish one `page_colorized` event to *user_id*'s channel.

    Args:
        user_id:   The reader who requested this page (never called for
                   lookahead-fanned-out pages, which have no live viewer).
        event:      The already-built `PageColorizedEvent`.
        redis_url:  Override for tests. Defaults to `settings.redis_url`.
    """
    settings = get_settings()
    client: aioredis.Redis = aioredis.Redis.from_url(
        redis_url or settings.redis_url, decode_responses=True
    )
    try:
        await client.publish(build_channel(user_id), event.model_dump_json())
    finally:
        await client.aclose()
    logger.info("ws_event_published", user_id=user_id, manga_id=event.manga_id)


class RedisWSBridge:
    """Background subscriber forwarding `ws:push:*` messages to `ConnectionManager`.

    Example::

        bridge = RedisWSBridge()
        await bridge.start()  # in lifespan startup
        ...
        await bridge.stop()   # in lifespan shutdown
    """

    def __init__(self, redis_url: str | None = None) -> None:
        settings = get_settings()
        self._redis_url = redis_url or settings.redis_url
        self._client: aioredis.Redis | None = None
        self._task: asyncio.Task[None] | None = None
        self._log = logger.bind(service="RedisWSBridge")

    async def start(self) -> None:
        """Open a Redis connection and start the background listen loop."""
        self._client = aioredis.Redis.from_url(self._redis_url, decode_responses=True)
        self._task = asyncio.create_task(self._listen())
        self._log.info("redis_ws_bridge_started")

    async def stop(self) -> None:
        """Cancel the listen loop and close the Redis connection."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._log.info("redis_ws_bridge_stopped")

    async def _listen(self) -> None:
        assert self._client is not None  # set by start() just above
        pubsub = self._client.pubsub()
        await pubsub.psubscribe(_CHANNEL_PATTERN)
        try:
            async for message in pubsub.listen():
                if message.get("type") != "pmessage":
                    continue
                await self._forward(message)
        finally:
            await pubsub.punsubscribe(_CHANNEL_PATTERN)
            await pubsub.aclose()  # type: ignore[no-untyped-call]  # redis-py's PubSub ships no stubs for this

    async def _forward(self, message: dict[str, object]) -> None:
        channel = str(message.get("channel", ""))
        user_id = channel[len(_CHANNEL_PREFIX) :]
        if not user_id:
            return
        raw = message.get("data")
        try:
            payload = PageColorizedEvent.model_validate_json(str(raw)).model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001 -- a malformed message must not kill the loop
            self._log.warning("redis_ws_bridge_bad_payload", channel=channel, error=str(exc))
            return
        await connection_manager.send_to_user(user_id, payload)


# Module-level singleton — one bridge per FastAPI process, started/stopped
# from main.py's lifespan alongside the DB/Redis pools.
redis_ws_bridge = RedisWSBridge()
