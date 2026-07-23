"""tests/unit/test_phase8_partial.py

Targeted tests for Phase 8's prerequisite backend work (P8.1-P8.5's reader
hooks need all of this to be real, not mocked):

  - MangaDexClient.get_chapter_feed via httpx.MockTransport (no real network).
  - /auth/login, /auth/signup — deterministic per-email JWT issuance.
  - The Redis Pub/Sub WS bridge: publish side (colorize_page's helper) and
    subscribe side (RedisWSBridge forwarding to ConnectionManager).
  - PriorityRouter.dispatch threading requesting_user_id through.
  - The reader router: cache-hit vs. cache-miss-dispatches, 404s, image serving.

PRD: F-4.2, F-4.3, F-5.1, F-5.2, F-5.3, F-5.7, F-5.9
Phase: P8 (prerequisite for P8.1-P8.5)
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.config.security import create_access_token, decode_access_token
from src.routers import reader as reader_module
from src.routers.auth import router as auth_router
from src.routers.reader import router as reader_router
from src.services.bw_proxy_cache import BWPage, BWProxyCache
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import ChapterFeedEntry, MangaDexClient
from src.services.priority_router import PriorityRouter
from src.utils.exceptions import ValidationError
from src.websocket import redis_bridge as redis_bridge_module
from src.websocket.connection_manager import ConnectionManager
from src.websocket.redis_bridge import RedisWSBridge, build_channel, publish_page_colorized

# ── MangaDexClient.get_chapter_feed ──────────────────────────────────────────


class TestGetChapterFeed:
    @staticmethod
    def _handler(request: httpx.Request) -> httpx.Response:
        assert "/manga/manga-1/feed" in str(request.url)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "chapter-uuid-1",
                        "attributes": {"chapter": "1", "pages": 18},
                    },
                    {
                        "id": "chapter-uuid-2",
                        "attributes": {"chapter": "2", "pages": 20},
                    },
                    # Missing chapter/pages must be skipped, not crash.
                    {"id": "chapter-uuid-bad", "attributes": {}},
                ]
            },
        )

    @pytest.mark.asyncio
    async def test_returns_parsed_entries_skipping_incomplete_ones(self) -> None:
        transport = httpx.MockTransport(self._handler)
        async with MangaDexClient(transport=transport) as client:
            entries = await client.get_chapter_feed("manga-1")

        assert entries == [
            ChapterFeedEntry(chapter_id="chapter-uuid-1", chapter_num="1", page_count=18),
            ChapterFeedEntry(chapter_id="chapter-uuid-2", chapter_num="2", page_count=20),
        ]

    @pytest.mark.asyncio
    async def test_empty_manga_id_rejected(self) -> None:
        async with MangaDexClient() as client:
            with pytest.raises(ValidationError):
                await client.get_chapter_feed("")


# ── /auth/login, /auth/signup ────────────────────────────────────────────────


def _auth_client() -> TestClient:
    """`get_db` overridden to a fake session with no reading_status rows —
    `/auth/login`'s login-triggered dispatch (P8.12) is exercised separately
    in `test_phase8_completion.py`; these tests only care about token issuance."""
    app = FastAPI()
    app.include_router(auth_router)

    async def _override_get_db():
        db = MagicMock()
        execute_result = MagicMock()
        execute_result.scalars.return_value.all.return_value = []
        db.execute = AsyncMock(return_value=execute_result)
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app)


class TestAuthRouter:
    def test_login_issues_decodable_jwt(self) -> None:
        response = _auth_client().post(
            "/auth/login", json={"email": "reader@example.com", "password": "anything"}
        )

        assert response.status_code == 200
        body = response.json()
        assert body["user"]["email"] == "reader@example.com"
        payload = decode_access_token(body["token"])
        assert payload["sub"] == body["user"]["id"]
        assert payload["email"] == "reader@example.com"

    def test_same_email_always_derives_same_user_id(self) -> None:
        client = _auth_client()
        first = client.post(
            "/auth/login", json={"email": "same@example.com", "password": "a"}
        ).json()
        second = client.post(
            "/auth/signup", json={"email": "same@example.com", "password": "b"}
        ).json()

        assert first["user"]["id"] == second["user"]["id"]

    def test_different_emails_derive_different_user_ids(self) -> None:
        client = _auth_client()
        first = client.post("/auth/login", json={"email": "a@example.com", "password": "x"}).json()
        second = client.post("/auth/login", json={"email": "b@example.com", "password": "x"}).json()

        assert first["user"]["id"] != second["user"]["id"]

    def test_empty_password_rejected(self) -> None:
        response = _auth_client().post(
            "/auth/login", json={"email": "reader@example.com", "password": ""}
        )
        assert response.status_code == 422


# ── Redis Pub/Sub WS bridge ───────────────────────────────────────────────────


class TestPublishPageColorized:
    @pytest.mark.asyncio
    async def test_publishes_to_the_requesting_users_channel(self, monkeypatch) -> None:
        from src.schemas.websocket import PageColorizedEvent

        fake_client = MagicMock()
        fake_client.publish = AsyncMock()
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            redis_bridge_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        event = PageColorizedEvent(
            manga_id="manga-1", chapter="5", page="0", image_url="/x", ttl_remaining_hours=1.0
        )
        await publish_page_colorized("user-1", event)

        fake_client.publish.assert_awaited_once()
        channel, payload = fake_client.publish.call_args.args
        assert channel == build_channel("user-1")
        assert json.loads(payload)["manga_id"] == "manga-1"


class TestRedisWSBridgeForward:
    @pytest.mark.asyncio
    async def test_forwards_valid_message_to_connection_manager(self) -> None:
        from src.schemas.websocket import PageColorizedEvent

        bridge = RedisWSBridge()
        manager = ConnectionManager()
        monkeypatch_target = redis_bridge_module.connection_manager
        try:
            redis_bridge_module.connection_manager = manager  # type: ignore[attr-defined]
            manager.send_to_user = AsyncMock(return_value=1)  # type: ignore[method-assign]

            event = PageColorizedEvent(
                manga_id="manga-1", chapter="5", page="0", image_url="/x", ttl_remaining_hours=1.0
            )
            message = {
                "type": "pmessage",
                "channel": build_channel("user-1"),
                "data": event.model_dump_json(),
            }
            await bridge._forward(message)

            manager.send_to_user.assert_awaited_once()
            called_user_id = manager.send_to_user.call_args.args[0]
            assert called_user_id == "user-1"
        finally:
            redis_bridge_module.connection_manager = monkeypatch_target  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_malformed_payload_is_dropped_not_raised(self) -> None:
        bridge = RedisWSBridge()
        message = {"type": "pmessage", "channel": build_channel("user-1"), "data": "not-json"}
        await bridge._forward(message)  # must not raise


# ── PriorityRouter.dispatch threads requesting_user_id ───────────────────────


class TestPriorityRouterRequestingUserId:
    def test_requesting_user_id_reaches_apply_async_kwargs(self, monkeypatch) -> None:
        from src.models.reading_status import ReadingStatus

        mock_apply_async = MagicMock()
        monkeypatch.setattr(
            "src.services.priority_router.colorize_page.apply_async", mock_apply_async
        )
        router = PriorityRouter()
        reading_status = ReadingStatus(
            user_id="user-1", manga_id="manga-1", current_chapter="5", current_page=0
        )

        router.dispatch(
            anime_id="anime-1",
            manga_id="manga-1",
            chapter_id="chapter-5",
            chapter="5",
            page="0",
            page_index=0,
            reading_status=reading_status,
            requesting_user_id="user-1",
        )

        assert mock_apply_async.call_args.kwargs["kwargs"]["requesting_user_id"] == "user-1"


# ── Reader router ──────────────────────────────────────────────────────────


def _reader_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(reader_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


def _fake_db(anime: object | None) -> MagicMock:
    db = MagicMock()
    db.get = AsyncMock(return_value=anime)
    execute_result = MagicMock()
    execute_result.scalar_one_or_none = MagicMock(return_value=None)
    db.execute = AsyncMock(return_value=execute_result)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.commit = AsyncMock()
    return db


def _auth_header() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id='user-1')}"}


class _FakeMangaDexClient:
    def __init__(self, feed: list[ChapterFeedEntry]) -> None:
        self._feed = feed

    async def __aenter__(self) -> _FakeMangaDexClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get_chapter_feed(self, manga_id: str) -> list[ChapterFeedEntry]:
        return self._feed


class TestGetChapterPagesRoute:
    def test_requires_authentication(self) -> None:
        app = _reader_app(_fake_db(None))
        response = TestClient(app).get("/manga/anime-1/chapter/5")
        assert response.status_code == 401

    def test_404_when_anime_unknown_or_unmapped(self, monkeypatch) -> None:
        app = _reader_app(_fake_db(None))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5", headers=_auth_header()
        )
        assert response.status_code == 404

    def test_404_when_chapter_not_found_in_feed(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        monkeypatch.setattr(
            reader_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient([])
        )
        app = _reader_app(_fake_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5", headers=_auth_header()
        )
        assert response.status_code == 404

    def test_cache_hit_marks_colorized_without_dispatch(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        feed = [ChapterFeedEntry(chapter_id="ch-5", chapter_num="5", page_count=2)]
        monkeypatch.setattr(
            reader_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient(feed)
        )
        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=True))
        dispatch_mock = MagicMock()
        monkeypatch.setattr(PriorityRouter, "dispatch", dispatch_mock)

        app = _reader_app(_fake_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5", headers=_auth_header()
        )

        assert response.status_code == 200
        body = response.json()
        assert body["chapter_id"] == "ch-5"
        assert all(p["status"] == "colorized" for p in body["pages"])
        assert all(p["colorized_url"] is not None for p in body["pages"])
        dispatch_mock.assert_not_called()

    def test_cache_miss_dispatches_with_requesting_user_id(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        feed = [ChapterFeedEntry(chapter_id="ch-5", chapter_num="5", page_count=1)]
        monkeypatch.setattr(
            reader_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient(feed)
        )
        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=False))
        dispatch_mock = MagicMock()
        monkeypatch.setattr(PriorityRouter, "dispatch", dispatch_mock)

        app = _reader_app(_fake_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5", headers=_auth_header()
        )

        assert response.status_code == 200
        body = response.json()
        assert body["pages"][0]["status"] == "colorizing"
        assert body["pages"][0]["colorized_url"] is None
        dispatch_mock.assert_called_once()
        assert dispatch_mock.call_args.kwargs["requesting_user_id"] == "user-1"
        assert dispatch_mock.call_args.kwargs["chapter_id"] == "ch-5"


class TestGetPageImageRoute:
    def test_colorized_404_when_not_cached(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        monkeypatch.setattr(CacheManager, "get_colorized_page", AsyncMock(return_value=None))

        app = _reader_app(_fake_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5/page/0/image?variant=colorized",
            headers=_auth_header(),
        )
        assert response.status_code == 404

    def test_colorized_returns_cached_bytes(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        monkeypatch.setattr(
            CacheManager, "get_colorized_page", AsyncMock(return_value=b"webp-bytes")
        )

        app = _reader_app(_fake_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5/page/0/image?variant=colorized",
            headers=_auth_header(),
        )
        assert response.status_code == 200
        assert response.content == b"webp-bytes"
        assert response.headers["content-type"] == "image/webp"

    def test_bw_uses_supplied_chapter_id_without_a_feed_call(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        get_or_fetch = AsyncMock(
            return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")
        )
        monkeypatch.setattr(BWProxyCache, "get_or_fetch", get_or_fetch)

        def _unexpected(*a: object, **kw: object) -> None:
            raise AssertionError(
                "get_chapter_feed should not be called when chapter_id is supplied"
            )

        monkeypatch.setattr(reader_module, "MangaDexClient", _unexpected)

        app = _reader_app(_fake_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/5/page/0/image"
            "?variant=bw&chapter_id=ch-5",
            headers=_auth_header(),
        )

        assert response.status_code == 200
        assert response.content == b"jpg-bytes"
        get_or_fetch.assert_awaited_once_with("ch-5", 0)
