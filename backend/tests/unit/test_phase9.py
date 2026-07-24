"""tests/unit/test_phase9.py

Targeted tests for Phase 9 — Real Accounts, Real Catalog & Library:

  - google_oauth_client: PKCE generation, Redis state store/consume
    round-trip (one-time use), ID token claim verification, code exchange.
  - /auth/google/login, /auth/google/callback — redirect shapes, user
    upsert-by-google_sub idempotency, JWT minting.
  - MangaDexClient.get_popular/get_manga_by_id — real catalog parsing.
  - /manga (catalog list) and /manga/detail/{id} — get-or-create
    anime_metadata, optional plan-to-read upsert (signed-in vs. anonymous).
  - Library's new "plan_to_read" status branch.

PRD: F-5.12, F-5.13, F-5.6, F-5.8
Phase: P9
"""

from __future__ import annotations

import urllib.parse
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.config.security import decode_access_token, get_current_user_id_optional
from src.models.reading_status import ReadingStatus
from src.routers import auth as auth_module
from src.routers import catalog as catalog_module
from src.routers.auth import router as auth_router
from src.routers.catalog import router as catalog_router
from src.routers.library import router as library_router
from src.services import google_oauth_client as google
from src.services.mangadex_client import ChapterFeedEntry, MangaDexClient, MangaListEntry
from src.utils.exceptions import AuthenticationError, ValidationError

# ── PKCE + Redis state round-trip ────────────────────────────────────────────


class TestPKCE:
    def test_generate_pkce_pair_shape(self) -> None:
        pkce = google.generate_pkce_pair()
        assert pkce.state and pkce.code_verifier and pkce.code_challenge
        assert pkce.code_challenge != pkce.code_verifier

    @pytest.mark.asyncio
    async def test_store_then_consume_round_trip(self) -> None:
        store: dict[str, bytes] = {}
        redis = MagicMock()

        async def _set(key, value, ex=None):
            store[key] = value.encode() if isinstance(value, str) else value

        async def _get(key):
            return store.get(key)

        async def _delete(key):
            store.pop(key, None)

        redis.set = AsyncMock(side_effect=_set)
        redis.get = AsyncMock(side_effect=_get)
        redis.delete = AsyncMock(side_effect=_delete)

        await google.store_code_verifier(redis, "state-1", "verifier-1")
        verifier = await google.consume_code_verifier(redis, "state-1")
        assert verifier == "verifier-1"

    @pytest.mark.asyncio
    async def test_consume_unknown_state_raises(self) -> None:
        redis = MagicMock()
        redis.get = AsyncMock(return_value=None)
        with pytest.raises(ValidationError):
            await google.consume_code_verifier(redis, "never-issued")

    @pytest.mark.asyncio
    async def test_consume_is_one_time_use(self) -> None:
        store: dict[str, bytes] = {"oauth:google:state:s": b"v"}
        redis = MagicMock()

        async def _get(key):
            return store.get(key)

        async def _delete(key):
            store.pop(key, None)

        redis.get = AsyncMock(side_effect=_get)
        redis.delete = AsyncMock(side_effect=_delete)

        first = await google.consume_code_verifier(redis, "s")
        assert first == "v"
        with pytest.raises(ValidationError):
            await google.consume_code_verifier(redis, "s")


class TestBuildAuthorizationUrl:
    def test_contains_pkce_and_client_params(self) -> None:
        url = google.build_authorization_url("state-1", "challenge-1")
        assert "state=state-1" in url
        assert "code_challenge=challenge-1" in url
        assert "code_challenge_method=S256" in url
        assert "response_type=code" in url


# ── ID token verification ────────────────────────────────────────────────────


class TestVerifyIdToken:
    def _patch_decode(self, monkeypatch, payload: dict) -> None:
        monkeypatch.setattr(
            google._jwks_client,
            "get_signing_key_from_jwt",
            MagicMock(return_value=SimpleNamespace(key="k")),
        )
        monkeypatch.setattr(jwt, "decode", MagicMock(return_value=payload))

    def test_valid_token_extracts_identity(self, monkeypatch) -> None:
        self._patch_decode(
            monkeypatch,
            {
                "iss": "https://accounts.google.com",
                "sub": "google-sub-1",
                "email": "reader@example.com",
                "name": "Reader",
                "picture": "https://example.com/avatar.png",
            },
        )
        identity = google.verify_id_token("fake.jwt.token")
        assert identity.sub == "google-sub-1"
        assert identity.email == "reader@example.com"
        assert identity.name == "Reader"
        assert identity.avatar_url == "https://example.com/avatar.png"

    def test_wrong_issuer_rejected(self, monkeypatch) -> None:
        self._patch_decode(
            monkeypatch, {"iss": "https://evil.example.com", "sub": "x", "email": "a@example.com"}
        )
        with pytest.raises(AuthenticationError):
            google.verify_id_token("fake.jwt.token")

    def test_missing_email_rejected(self, monkeypatch) -> None:
        self._patch_decode(monkeypatch, {"iss": "accounts.google.com", "sub": "x"})
        with pytest.raises(AuthenticationError):
            google.verify_id_token("fake.jwt.token")

    def test_invalid_signature_rejected(self, monkeypatch) -> None:
        monkeypatch.setattr(
            google._jwks_client,
            "get_signing_key_from_jwt",
            MagicMock(return_value=SimpleNamespace(key="k")),
        )

        def _raise(*a, **kw):
            raise jwt.InvalidSignatureError("bad signature")

        monkeypatch.setattr(jwt, "decode", _raise)
        with pytest.raises(AuthenticationError):
            google.verify_id_token("fake.jwt.token")


# ── exchange_code ─────────────────────────────────────────────────────────────


class TestExchangeCode:
    @pytest.mark.asyncio
    async def test_happy_path_returns_id_token(self) -> None:
        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"id_token": "the-id-token"})

        token = await google.exchange_code(
            "code-1", "verifier-1", transport=httpx.MockTransport(_handler)
        )
        assert token == "the-id-token"

    @pytest.mark.asyncio
    async def test_missing_id_token_raises_authentication_error(self) -> None:
        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"access_token": "not-what-we-need"})

        with pytest.raises(AuthenticationError):
            await google.exchange_code(
                "code-1", "verifier-1", transport=httpx.MockTransport(_handler)
            )

    @pytest.mark.asyncio
    async def test_4xx_raises_authentication_error_not_retried(self) -> None:
        # A 400 (bad client_secret, redirect_uri mismatch, reused/expired
        # code, ...) can never succeed by retrying with the same
        # authorization code — must raise AuthenticationError so retry.py's
        # non-retryable list short-circuits it immediately (real bug found
        # live: retrying a doomed exchange burned ~20s and let a slow UI's
        # second callback attempt land on an already-consumed OAuth state).
        call_count = 0

        def _handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            return httpx.Response(400, json={"error": "invalid_grant"})

        with pytest.raises(AuthenticationError):
            await google.exchange_code(
                "code-1", "verifier-1", transport=httpx.MockTransport(_handler)
            )
        assert call_count == 1


# ── /auth/google/login, /auth/google/callback ───────────────────────────────


def _auth_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


class TestGoogleLogin:
    def test_redirects_to_google_with_pkce(self, monkeypatch) -> None:
        redis = MagicMock()
        redis.set = AsyncMock()

        async def _fake_get_redis():
            yield redis

        app = _auth_app(MagicMock())
        from src.config.redis import get_redis

        app.dependency_overrides[get_redis] = _fake_get_redis

        response = TestClient(app).get("/auth/google/login", follow_redirects=False)
        assert response.status_code == 307
        location = response.headers["location"]
        assert "accounts.google.com" in location
        assert "code_challenge=" in location
        assert "state=" in location
        redis.set.assert_awaited_once()


class TestGoogleCallback:
    def _override_redis(self, app: FastAPI, verifier: str = "verifier-1") -> None:
        from src.config.redis import get_redis

        redis = MagicMock()
        redis.get = AsyncMock(return_value=verifier)
        redis.delete = AsyncMock()

        async def _fake_get_redis():
            yield redis

        app.dependency_overrides[get_redis] = _fake_get_redis

    def test_missing_code_or_state_is_400(self) -> None:
        app = _auth_app(MagicMock())
        self._override_redis(app)
        response = TestClient(app).get("/auth/google/callback")
        assert response.status_code == 400

    def test_google_error_param_is_400(self) -> None:
        app = _auth_app(MagicMock())
        self._override_redis(app)
        response = TestClient(app).get("/auth/google/callback?error=access_denied")
        assert response.status_code == 400

    def test_happy_path_upserts_user_and_redirects_with_token(self, monkeypatch) -> None:
        db = MagicMock()
        user_result = MagicMock()
        user_result.scalar_one_or_none.return_value = None  # no existing user -> insert
        reading_status_result = MagicMock()
        reading_status_result.scalars.return_value.all.return_value = []
        db.execute = AsyncMock(side_effect=[user_result, reading_status_result])
        db.add = MagicMock()
        db.commit = AsyncMock()

        async def _refresh(obj):
            # Simulate the DB assigning a real UUID-shaped id on flush/commit.
            if not getattr(obj, "id", None):
                obj.id = "11111111-1111-1111-1111-111111111111"

        db.refresh = AsyncMock(side_effect=_refresh)

        monkeypatch.setattr(
            auth_module.google,
            "exchange_code",
            AsyncMock(return_value="fake-id-token"),
        )
        monkeypatch.setattr(
            auth_module.google,
            "verify_id_token",
            MagicMock(
                return_value=google.GoogleIdentity(
                    sub="google-sub-1",
                    email="reader@example.com",
                    name="Reader",
                    avatar_url=None,
                )
            ),
        )

        app = _auth_app(db)
        self._override_redis(app)

        response = TestClient(app).get(
            "/auth/google/callback?code=abc&state=state-1", follow_redirects=False
        )
        assert response.status_code == 302
        location = response.headers["location"]
        assert location.startswith("http://localhost:3000/auth/callback?")
        assert "token=" in location

        token = location.split("token=")[1].split("&")[0]
        payload = decode_access_token(urllib.parse.unquote(token))
        assert payload["email"] == "reader@example.com"
        assert payload["sub"] == "11111111-1111-1111-1111-111111111111"

    def test_invalid_state_is_400(self) -> None:
        app = _auth_app(MagicMock())
        from src.config.redis import get_redis

        redis = MagicMock()
        redis.get = AsyncMock(return_value=None)

        async def _fake_get_redis():
            yield redis

        app.dependency_overrides[get_redis] = _fake_get_redis

        response = TestClient(app).get("/auth/google/callback?code=abc&state=unknown")
        assert response.status_code == 400


# ── MangaDexClient.get_popular / get_manga_by_id ─────────────────────────────

_LIST_ITEM = {
    "id": "manga-uuid-1",
    "attributes": {
        "title": {"en": "Test Manga"},
        "description": {"en": "A synopsis."},
        "status": "ongoing",
        "links": {"mal": "12345"},
    },
    "relationships": [
        {"type": "author", "id": "author-1"},
        {
            "type": "cover_art",
            "id": "cover-1",
            "attributes": {"fileName": "cover.jpg"},
        },
    ],
}


class TestGetPopular:
    @pytest.mark.asyncio
    async def test_parses_title_synopsis_cover_and_mal_id(self) -> None:
        def _handler(request: httpx.Request) -> httpx.Response:
            assert "/manga" in str(request.url)
            return httpx.Response(200, json={"data": [_LIST_ITEM]})

        async with MangaDexClient(transport=httpx.MockTransport(_handler)) as client:
            entries = await client.get_popular(limit=50)

        assert entries == [
            MangaListEntry(
                external_id="manga-uuid-1",
                title="Test Manga",
                synopsis="A synopsis.",
                status="ongoing",
                cover_url="https://uploads.mangadex.org/covers/manga-uuid-1/cover.jpg.512.jpg",
                mal_id=12345,
            )
        ]

    @pytest.mark.asyncio
    async def test_missing_cover_art_relationship_yields_none_cover(self) -> None:
        item = {
            "id": "manga-uuid-2",
            "attributes": {"title": {"en": "No Cover"}, "status": "completed"},
            "relationships": [],
        }

        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": [item]})

        async with MangaDexClient(transport=httpx.MockTransport(_handler)) as client:
            entries = await client.get_popular()

        assert entries[0].cover_url is None
        assert entries[0].mal_id is None


class TestGetMangaById:
    @pytest.mark.asyncio
    async def test_parses_single_manga_detail(self) -> None:
        def _handler(request: httpx.Request) -> httpx.Response:
            assert "/manga/manga-uuid-1" in str(request.url)
            return httpx.Response(200, json={"data": _LIST_ITEM})

        async with MangaDexClient(transport=httpx.MockTransport(_handler)) as client:
            entry = await client.get_manga_by_id("manga-uuid-1")

        assert entry.title == "Test Manga"
        assert entry.status == "ongoing"

    @pytest.mark.asyncio
    async def test_empty_id_rejected(self) -> None:
        async with MangaDexClient() as client:
            with pytest.raises(ValidationError):
                await client.get_manga_by_id("")


# ── /manga (catalog list) + /manga/detail/{id} ──────────────────────────────


def _catalog_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(catalog_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


class _FakeMangaDexClient:
    def __init__(self, entry: MangaListEntry, feed: list[ChapterFeedEntry] | None = None) -> None:
        self._entry = entry
        self._feed = feed or []

    async def __aenter__(self) -> _FakeMangaDexClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get_popular(self, limit: int = 50, query: str | None = None):
        return [self._entry]

    async def get_manga_by_id(self, external_id: str) -> MangaListEntry:
        return self._entry

    async def get_chapter_feed(self, manga_id: str) -> list[ChapterFeedEntry]:
        return self._feed


_ENTRY = MangaListEntry(
    external_id="manga-uuid-1",
    title="Test Manga",
    synopsis="A synopsis.",
    status="ongoing",
    cover_url="https://uploads.mangadex.org/covers/manga-uuid-1/cover.jpg.512.jpg",
    mal_id=None,
)


class TestCatalogListRoute:
    def test_returns_mapped_entries(self, monkeypatch) -> None:
        # A non-empty, real-paged feed — the fix in catalog.py now also
        # checks each entry's readability before including it (below),
        # so this fixture needs at least one real chapter to stay included;
        # the filter itself is covered separately in
        # test_catalog_licensing_filter.py.
        monkeypatch.setattr(
            catalog_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(
                _ENTRY, feed=[ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=1)]
            ),
        )
        app = _catalog_app(MagicMock())
        response = TestClient(app).get("/manga?limit=10")
        assert response.status_code == 200
        body = response.json()
        assert body[0]["id"] == "manga-uuid-1"
        assert body[0]["title"] == "Test Manga"


class TestMangaDetailRoute:
    def test_anonymous_view_creates_anime_row_but_no_reading_status(self, monkeypatch) -> None:
        monkeypatch.setattr(
            catalog_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(
                _ENTRY, feed=[ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=1)]
            ),
        )
        db = MagicMock()
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = None  # no local row yet -> create
        db.execute = AsyncMock(return_value=anime_result)
        db.add = MagicMock()
        db.commit = AsyncMock()

        async def _refresh(obj):
            obj.id = "22222222-2222-2222-2222-222222222222"

        db.refresh = AsyncMock(side_effect=_refresh)

        app = _catalog_app(db)
        response = TestClient(app).get("/manga/detail/manga-uuid-1")
        assert response.status_code == 200
        body = response.json()
        assert body["anime_id"] == "22222222-2222-2222-2222-222222222222"
        assert body["plan_to_read_added"] is False
        assert body["chapter_count"] == 1
        # Only the anime_metadata get-or-create ran — no reading_status query for an anonymous caller.
        assert db.execute.await_count == 1

    def test_signed_in_view_adds_plan_to_read_once(self, monkeypatch) -> None:
        monkeypatch.setattr(
            catalog_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient(_ENTRY)
        )
        existing_anime = SimpleNamespace(id="anime-1", external_id="manga-uuid-1")

        db = MagicMock()
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = existing_anime
        reading_status_result = MagicMock()
        reading_status_result.scalar_one_or_none.return_value = None  # no row yet -> insert
        db.execute = AsyncMock(side_effect=[anime_result, reading_status_result])
        db.add = MagicMock()
        db.commit = AsyncMock()

        app = _catalog_app(db)

        async def _fake_user_id():
            return "user-1"

        app.dependency_overrides[get_current_user_id_optional] = _fake_user_id

        response = TestClient(app).get("/manga/detail/manga-uuid-1")
        assert response.status_code == 200
        body = response.json()
        assert body["anime_id"] == "anime-1"
        assert body["plan_to_read_added"] is True
        db.add.assert_called_once()
        added_row = db.add.call_args.args[0]
        assert isinstance(added_row, ReadingStatus)
        assert added_row.current_chapter is None

    def test_signed_in_view_does_not_clobber_existing_progress(self, monkeypatch) -> None:
        monkeypatch.setattr(
            catalog_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient(_ENTRY)
        )
        existing_anime = SimpleNamespace(id="anime-1", external_id="manga-uuid-1")
        existing_progress = ReadingStatus(
            user_id="user-1", manga_id="manga-uuid-1", current_chapter="5", current_page=3
        )

        db = MagicMock()
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = existing_anime
        reading_status_result = MagicMock()
        reading_status_result.scalar_one_or_none.return_value = existing_progress
        db.execute = AsyncMock(side_effect=[anime_result, reading_status_result])
        db.add = MagicMock()

        app = _catalog_app(db)

        async def _fake_user_id():
            return "user-1"

        app.dependency_overrides[get_current_user_id_optional] = _fake_user_id

        response = TestClient(app).get("/manga/detail/manga-uuid-1")
        assert response.status_code == 200
        assert response.json()["plan_to_read_added"] is False
        db.add.assert_not_called()


# ── Library: plan_to_read status ────────────────────────────────────────────


def _library_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(library_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


class TestLibraryPlanToRead:
    def test_null_chapter_row_reports_plan_to_read(self, monkeypatch) -> None:
        from src.config.security import create_access_token

        row = ReadingStatus(
            user_id="user-1",
            manga_id="manga-uuid-1",
            current_chapter=None,
            current_page=0,
            colorization_mode="auto",
        )
        anime = SimpleNamespace(
            id="anime-1", title="Test Manga", cover_url=None, episode_count=None
        )

        db = MagicMock()
        reading_status_result = MagicMock()
        reading_status_result.scalars.return_value.all.return_value = [row]
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = anime
        db.execute = AsyncMock(side_effect=[reading_status_result, anime_result])

        app = _library_app(db)
        headers = {"Authorization": f"Bearer {create_access_token(user_id='user-1')}"}
        response = TestClient(app).get("/reading-status", headers=headers)

        assert response.status_code == 200
        body = response.json()
        assert body[0]["status"] == "plan_to_read"
        assert body[0]["chapter"] is None
        assert body[0]["page"] is None
        assert body[0]["total_pages"] is None
