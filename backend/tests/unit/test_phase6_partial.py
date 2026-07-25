"""tests/unit/test_phase6_partial.py

P6.1-P6.6 — Targeted tests for Caching, Delivery, & Observability:
  - CacheManager.invalidate_colorized_page (P6.1).
  - BWProxyCache: key pattern, Redis hit, S3 hit (Redis miss), full miss
    falling through to MangaDex + write-through to both stores (P6.2).
  - ConnectionManager: connect/disconnect/broadcast/dead-socket handling
    (P6.3).
  - `/ws/reader/{user_id}` auth + push round-trip (P6.4).
  - PageColorizedEvent schema (P6.5).
  - utils/metrics.py: cache hit/miss counters, inference duration
    histogram, queue depth sampling (P6.6).

PRD: F-4.1, F-4.2, F-4.3, F-4.4
Phase: P6.1-P6.6
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from src.config.security import create_access_token
from src.main import create_app
from src.schemas.websocket import PageColorizedEvent
from src.services import bw_proxy_cache as bw_proxy_cache_module
from src.services import cache_manager as cache_manager_module
from src.services import mangadex_client as mangadex_client_module
from src.services.bw_proxy_cache import BWPage, BWProxyCache
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import MangaDexClient as RealMangaDexClient
from src.utils import metrics as metrics_module
from src.websocket.connection_manager import ConnectionManager

# ── P6.1 — CacheManager.invalidate_colorized_page ───────────────────────────


class TestCacheManagerInvalidate:
    @pytest.mark.asyncio
    async def test_invalidate_deletes_key_and_reports_existed(self, monkeypatch):
        fake_client = MagicMock()
        fake_client.delete = AsyncMock(return_value=1)
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        deleted = await CacheManager().invalidate_colorized_page("manga-1", "5", "1")

        assert deleted is True
        fake_client.delete.assert_awaited_once_with("color:manga-1:5:1")

    @pytest.mark.asyncio
    async def test_invalidate_missing_key_returns_false(self, monkeypatch):
        fake_client = MagicMock()
        fake_client.delete = AsyncMock(return_value=0)
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        deleted = await CacheManager().invalidate_colorized_page("manga-1", "5", "1")

        assert deleted is False


# ── P6.2 — BWProxyCache ──────────────────────────────────────────────────────


def _make_bw_cache(monkeypatch) -> tuple[BWProxyCache, MagicMock]:
    """Construct a BWProxyCache with a stubbed boto3 S3 client.

    The real S3 client is a lazy module-level singleton (built once per
    process, not per `BWProxyCache()` instantiation — boto3.client("s3")
    construction can block on credential resolution, so it's shared across
    instances rather than rebuilt on every request). Resetting it here
    before patching `boto3.client` keeps each test's `fake_s3` isolated
    instead of every test after the first silently reusing whichever
    mock happened to build the singleton first.
    """
    monkeypatch.setattr(bw_proxy_cache_module, "_s3_client", None)
    fake_s3 = MagicMock()
    monkeypatch.setattr(bw_proxy_cache_module.boto3, "client", MagicMock(return_value=fake_s3))
    # BWProxyCache now treats "no S3 credentials configured at all" as a
    # permanent condition and skips the S3 tier entirely rather than
    # retrying something that can never succeed — these tests exercise
    # the S3 tier itself, so they need credentials present to ever reach
    # `fake_s3`, same as a real deployment that has S3 actually set up.
    test_settings = bw_proxy_cache_module.get_settings().model_copy(
        update={"s3_access_key_id": "test-key", "s3_secret_access_key": "test-secret"}
    )
    monkeypatch.setattr(bw_proxy_cache_module, "get_settings", lambda: test_settings)
    cache = BWProxyCache(bucket="test-bucket", prefix="bw-proxy")
    return cache, fake_s3


class TestBWProxyCache:
    def test_build_key_is_stable_and_prefixed(self):
        key_a = BWProxyCache.build_key("chapter-1", 0, False)
        key_b = BWProxyCache.build_key("chapter-1", 0, False)
        key_c = BWProxyCache.build_key("chapter-1", 1, False)

        assert key_a == key_b
        assert key_a != key_c
        assert key_a.startswith("bw_proxy:")

    @pytest.mark.asyncio
    async def test_redis_hit_skips_s3_and_origin(self, monkeypatch):
        cache, fake_s3 = _make_bw_cache(monkeypatch)

        fake_redis = MagicMock()
        fake_redis.hgetall = AsyncMock(
            return_value={b"content": b"cached-bytes", b"content_type": b"image/png"}
        )
        fake_redis.aclose = AsyncMock()
        monkeypatch.setattr(
            bw_proxy_cache_module.aioredis.Redis,
            "from_url",
            MagicMock(return_value=fake_redis),
        )

        result = await cache.get_or_fetch("chapter-1", 0)

        assert result == BWPage(content=b"cached-bytes", content_type="image/png")
        fake_s3.get_object.assert_not_called()

    @pytest.mark.asyncio
    async def test_redis_miss_s3_hit_writes_back_to_redis(self, monkeypatch):
        cache, fake_s3 = _make_bw_cache(monkeypatch)

        fake_redis = MagicMock()
        fake_redis.hgetall = AsyncMock(return_value={})
        fake_redis.hset = AsyncMock()
        fake_redis.expire = AsyncMock()
        fake_redis.aclose = AsyncMock()
        monkeypatch.setattr(
            bw_proxy_cache_module.aioredis.Redis,
            "from_url",
            MagicMock(return_value=fake_redis),
        )

        body = MagicMock()
        body.read.return_value = b"s3-bytes"
        fake_s3.get_object.return_value = {"Body": body, "ContentType": "image/jpeg"}

        result = await cache.get_or_fetch("chapter-1", 0)

        assert result == BWPage(content=b"s3-bytes", content_type="image/jpeg")
        fake_redis.hset.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_full_miss_fetches_origin_and_writes_through(self, monkeypatch):
        # The mangadex_client module-level circuit breaker is a process-wide
        # singleton other test files intentionally trip OPEN to exercise
        # retry/circuit-breaker behavior; reset it here rather than depend
        # on suite run order.
        mangadex_client_module._mangadex_circuit_breaker.reset()

        cache, fake_s3 = _make_bw_cache(monkeypatch)

        fake_redis = MagicMock()
        fake_redis.hgetall = AsyncMock(return_value={})
        fake_redis.hset = AsyncMock()
        fake_redis.expire = AsyncMock()
        fake_redis.aclose = AsyncMock()
        monkeypatch.setattr(
            bw_proxy_cache_module.aioredis.Redis,
            "from_url",
            MagicMock(return_value=fake_redis),
        )

        fake_s3.get_object.side_effect = ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

        async def _handler(request: httpx.Request) -> httpx.Response:
            if "/at-home/server/" in str(request.url):
                return httpx.Response(
                    200,
                    json={
                        "baseUrl": "https://cdn.example",
                        "chapter": {"hash": "abc", "data": ["p1.jpg"], "dataSaver": []},
                    },
                )
            return httpx.Response(
                200, content=b"origin-bytes", headers={"content-type": "image/jpeg"}
            )

        monkeypatch.setattr(
            bw_proxy_cache_module,
            "MangaDexClient",
            lambda: RealMangaDexClient(transport=httpx.MockTransport(_handler)),
        )

        result = await cache.get_or_fetch("chapter-1", 0)

        assert result.content == b"origin-bytes"
        fake_redis.hset.assert_awaited_once()
        fake_s3.put_object.assert_called_once()

    @pytest.mark.asyncio
    async def test_missing_s3_credentials_skips_s3_tier_entirely(self, monkeypatch):
        """No access key/secret configured is permanent, not transient — a
        cold miss should go straight from Redis to MangaDex without ever
        touching S3 (real bug found live: retrying a structurally-broken S3
        tier wasted ~3.4s of backoff on every cold miss)."""
        mangadex_client_module._mangadex_circuit_breaker.reset()

        monkeypatch.setattr(bw_proxy_cache_module, "_s3_client", None)
        fake_s3 = MagicMock()
        monkeypatch.setattr(bw_proxy_cache_module.boto3, "client", MagicMock(return_value=fake_s3))
        cache = BWProxyCache(bucket="test-bucket", prefix="bw-proxy")
        assert cache._s3_configured is False

        fake_redis = MagicMock()
        fake_redis.hgetall = AsyncMock(return_value={})
        fake_redis.hset = AsyncMock()
        fake_redis.expire = AsyncMock()
        fake_redis.aclose = AsyncMock()
        monkeypatch.setattr(
            bw_proxy_cache_module.aioredis.Redis,
            "from_url",
            MagicMock(return_value=fake_redis),
        )

        async def _handler(request: httpx.Request) -> httpx.Response:
            if "/at-home/server/" in str(request.url):
                return httpx.Response(
                    200,
                    json={
                        "baseUrl": "https://cdn.example",
                        "chapter": {"hash": "abc", "data": ["p1.jpg"], "dataSaver": []},
                    },
                )
            return httpx.Response(
                200, content=b"origin-bytes", headers={"content-type": "image/jpeg"}
            )

        monkeypatch.setattr(
            bw_proxy_cache_module,
            "MangaDexClient",
            lambda: RealMangaDexClient(transport=httpx.MockTransport(_handler)),
        )

        result = await cache.get_or_fetch("chapter-1", 0)

        assert result.content == b"origin-bytes"
        fake_s3.get_object.assert_not_called()
        fake_s3.put_object.assert_not_called()


# ── P6.3 — ConnectionManager ─────────────────────────────────────────────────


class _FakeWebSocket:
    def __init__(self, fail_send: bool = False) -> None:
        self.accepted = False
        self.sent: list[dict] = []
        self._fail_send = fail_send

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, message: dict) -> None:
        if self._fail_send:
            raise RuntimeError("connection reset")
        self.sent.append(message)


class TestConnectionManager:
    @pytest.mark.asyncio
    async def test_connect_registers_and_accepts(self):
        manager = ConnectionManager()
        ws = _FakeWebSocket()

        await manager.connect("user-1", ws)  # type: ignore[arg-type]

        assert ws.accepted is True
        assert manager.connection_count("user-1") == 1

    @pytest.mark.asyncio
    async def test_send_to_user_broadcasts_to_all_connections(self):
        manager = ConnectionManager()
        ws1, ws2 = _FakeWebSocket(), _FakeWebSocket()
        await manager.connect("user-1", ws1)  # type: ignore[arg-type]
        await manager.connect("user-1", ws2)  # type: ignore[arg-type]

        sent = await manager.send_to_user("user-1", {"event": "page_colorized"})

        assert sent == 2
        assert ws1.sent == [{"event": "page_colorized"}]
        assert ws2.sent == [{"event": "page_colorized"}]

    @pytest.mark.asyncio
    async def test_send_to_user_drops_dead_connection_without_failing_others(self):
        manager = ConnectionManager()
        dead, alive = _FakeWebSocket(fail_send=True), _FakeWebSocket()
        await manager.connect("user-1", dead)  # type: ignore[arg-type]
        await manager.connect("user-1", alive)  # type: ignore[arg-type]

        sent = await manager.send_to_user("user-1", {"event": "page_colorized"})

        assert sent == 1
        assert manager.connection_count("user-1") == 1

    @pytest.mark.asyncio
    async def test_disconnect_removes_user_entirely_when_last_connection_leaves(self):
        manager = ConnectionManager()
        ws = _FakeWebSocket()
        await manager.connect("user-1", ws)  # type: ignore[arg-type]

        await manager.disconnect("user-1", ws)  # type: ignore[arg-type]

        assert manager.connection_count("user-1") == 0
        assert "user-1" not in manager._connections

    @pytest.mark.asyncio
    async def test_send_to_user_with_no_connections_returns_zero(self):
        manager = ConnectionManager()
        assert await manager.send_to_user("nobody", {"event": "x"}) == 0


# ── P6.4 — /ws/reader/{user_id} ──────────────────────────────────────────────


class TestReaderWebSocketRouter:
    def test_rejects_missing_token(self):
        client = TestClient(create_app())
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/reader/user-1"):
                pass

    def test_rejects_mismatched_user(self):
        client = TestClient(create_app())
        token = create_access_token(user_id="someone-else")
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/ws/reader/user-1?token={token}"):
                pass

    def test_accepts_valid_token_and_can_be_pushed_to(self):
        client = TestClient(create_app())
        token = create_access_token(user_id="user-1")

        with client.websocket_connect(f"/ws/reader/user-1?token={token}"):
            from src.websocket.connection_manager import connection_manager

            assert connection_manager.connection_count("user-1") == 1


# ── P6.5 — PageColorizedEvent ────────────────────────────────────────────────


class TestPageColorizedEvent:
    def test_defaults_and_required_fields(self):
        event = PageColorizedEvent(
            manga_id="manga-1",
            chapter="5",
            page="1",
            image_url="https://cdn.example/p1.webp",
            ttl_remaining_hours=167.5,
        )

        assert event.event == "page_colorized"
        assert event.next_page_eta_ms is None

    def test_rejects_negative_ttl(self):
        with pytest.raises(ValidationError):
            PageColorizedEvent(
                manga_id="manga-1",
                chapter="5",
                page="1",
                image_url="https://cdn.example/p1.webp",
                ttl_remaining_hours=-1.0,
            )


# ── P6.6 — utils/metrics.py ──────────────────────────────────────────────────


class TestMetrics:
    def test_record_cache_hit_and_miss_increment_counters(self):
        before_hit = (
            REGISTRY.get_sample_value("cache_hits_total", {"cache_type": "unit_test_probe"}) or 0.0
        )
        before_miss = (
            REGISTRY.get_sample_value("cache_misses_total", {"cache_type": "unit_test_probe"})
            or 0.0
        )

        metrics_module.record_cache_hit("unit_test_probe")
        metrics_module.record_cache_miss("unit_test_probe")

        after_hit = REGISTRY.get_sample_value("cache_hits_total", {"cache_type": "unit_test_probe"})
        after_miss = REGISTRY.get_sample_value(
            "cache_misses_total", {"cache_type": "unit_test_probe"}
        )
        assert after_hit == before_hit + 1
        assert after_miss == before_miss + 1

    def test_record_inference_duration_observes_histogram(self):
        before = REGISTRY.get_sample_value("inference_duration_seconds_count") or 0.0

        metrics_module.record_inference_duration(4.2)

        after = REGISTRY.get_sample_value("inference_duration_seconds_count")
        assert after == before + 1

    @pytest.mark.asyncio
    async def test_sample_queue_depths_reads_llen_per_queue(self, monkeypatch):
        fake_redis = MagicMock()
        fake_redis.llen = AsyncMock(side_effect=[3, 0, 1])
        fake_redis.aclose = AsyncMock()
        monkeypatch.setattr(
            metrics_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_redis)
        )

        depths = await metrics_module.sample_queue_depths(("high", "low", "extraction"))

        assert depths == {"high": 3, "low": 0, "extraction": 1}
        assert REGISTRY.get_sample_value("queue_depth", {"queue": "high"}) == 3
