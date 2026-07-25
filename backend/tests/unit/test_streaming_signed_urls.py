"""tests/unit/test_streaming_signed_urls.py

Covers Steps A-C of the `experiment/backend` streaming-delivery experiment
(`streaming_technique.md` Steps 2-5):

  A — HMAC-signed expiring page-image URLs, the dependency that accepts them,
      and the manifest that mints them. The point is that a native `<img src>`
      can load page bytes with no request header, so these tests deliberately
      assert the *absence* of an Authorization header on the signed path — and
      that the old header path still works, since both stay live to be
      benchmarked against each other.
  B — Cache headers (`Cache-Control: immutable` + `ETag`/304), the bucketed
      expiry that makes a signed URL a stable cache key at all, colorized URLs
      content-addressed by DNA version, and the removal of the per-image
      Postgres query.
  C — MangaDex @Home direct CDN URLs in the manifest, with the origin proxy
      retained as the fallback.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.config.security import create_access_token
from src.config.settings import get_settings
from src.routers import reader as reader_module
from src.routers.reader import router as reader_router
from src.services.bw_proxy_cache import BWPage, BWProxyCache
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import AtHomeServer, ChapterFeedEntry
from src.services.priority_router import PriorityRouter
from src.utils.exceptions import AuthenticationError
from src.utils.signed_url import (
    bucketed_expiry,
    build_signed_url,
    is_signed,
    verify_signed_url,
)

_ANIME_ID = "00000000-0000-0000-0000-000000000001"
_IMAGE_PATH = f"/manga/{_ANIME_ID}/chapter/5/page/0/image"


@pytest.fixture(autouse=True)
def _no_rate_limiting(monkeypatch):
    """Disable the shared per-IP limiter for this module.

    `get_chapter_pages` is capped at 5/second per IP (P10.7), and these tests
    open a chapter many times in a row from one address — far faster than the
    human pacing the cap exists for. That cap is real behaviour with its own
    coverage in `test_phase6_completion.py`; leaving it on here would only
    inject 429s into assertions about manifest *contents*.
    """
    from src.middleware.rate_limit import limiter

    monkeypatch.setattr(limiter, "enabled", False)


# ── Signing primitives ──────────────────────────────────────────────────────


class TestSignAndVerify:
    def test_round_trip_accepts_its_own_url(self) -> None:
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw", "chapter_id": "ch-5"})
        path, _, query = url.partition("?")
        params = dict(pair.split("=", 1) for pair in query.split("&"))

        assert path == _IMAGE_PATH
        assert "sig" in params and "exp" in params
        verify_signed_url(path, params)  # does not raise

    def test_param_order_does_not_matter(self) -> None:
        """Canonicalization is order-independent — a client (or a proxy) may
        reorder query params without invalidating the signature."""
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw", "chapter_id": "ch-5"})
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))
        reordered = {k: params[k] for k in sorted(params, reverse=True)}

        verify_signed_url(_IMAGE_PATH, reordered)  # does not raise

    def test_tampered_variant_rejected(self) -> None:
        """A signature minted for the B&W variant cannot be repointed at the
        colorized one — every content-selecting param is inside the payload."""
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw", "chapter_id": "ch-5"})
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))
        params["variant"] = "colorized"

        with pytest.raises(AuthenticationError, match="Invalid URL signature"):
            verify_signed_url(_IMAGE_PATH, params)

    def test_tampered_path_rejected(self) -> None:
        """Page 0's signature does not unlock page 1."""
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw", "chapter_id": "ch-5"})
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))

        with pytest.raises(AuthenticationError, match="Invalid URL signature"):
            verify_signed_url(_IMAGE_PATH.replace("page/0", "page/1"), params)

    def test_holder_cannot_extend_own_expiry(self) -> None:
        """`exp` is signed, so pushing it forward invalidates the signature —
        the whole point of a bounded bearer capability."""
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=60)
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))
        params["exp"] = str(int(params["exp"]) + 86_400)

        with pytest.raises(AuthenticationError, match="Invalid URL signature"):
            verify_signed_url(_IMAGE_PATH, params)

    def test_expired_url_rejected(self) -> None:
        issued = int(time.time()) - 7200
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=60, now=issued)
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))

        with pytest.raises(AuthenticationError, match="expired"):
            verify_signed_url(_IMAGE_PATH, params)

    def test_url_valid_until_the_moment_it_expires(self) -> None:
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=60, now=1000)
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))
        expires_at = int(params["exp"])

        verify_signed_url(_IMAGE_PATH, params, now=expires_at)  # exactly at exp: still good
        with pytest.raises(AuthenticationError, match="expired"):
            verify_signed_url(_IMAGE_PATH, params, now=expires_at + 1)

    def test_missing_signature_rejected(self) -> None:
        with pytest.raises(AuthenticationError, match="Missing URL signature"):
            verify_signed_url(_IMAGE_PATH, {"variant": "bw", "exp": "9999999999"})

    def test_signature_without_expiry_rejected(self) -> None:
        with pytest.raises(AuthenticationError, match="missing an expiry"):
            verify_signed_url(_IMAGE_PATH, {"variant": "bw", "sig": "deadbeef"})

    def test_malformed_expiry_rejected(self) -> None:
        with pytest.raises(AuthenticationError, match="malformed expiry"):
            verify_signed_url(_IMAGE_PATH, {"exp": "not-a-number", "sig": "deadbeef"})

    def test_is_signed_detects_the_path_in_use(self) -> None:
        assert is_signed({"sig": "abc"}) is True
        assert is_signed({"variant": "bw"}) is False


class TestExpiryIsBucketed:
    """Step B's precondition: a signed URL must be a *stable* cache key.

    `sig` and `exp` are part of the URL, so a naive `now + ttl` expiry would
    mint a different URL on every chapter open, and a browser/CDN cache keyed
    on it could never hit — the cache headers would buy nothing for the exact
    repeat-view case they exist to fix.
    """

    def test_repeat_mints_in_one_window_are_byte_identical(self) -> None:
        """Both times sit inside window 2 (7200-10800 at a 3600s TTL), which is
        the case that matters: two chapter opens minutes apart must produce the
        same URL, or the browser cache has nothing to hit."""
        first = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=3600, now=7_300)
        later = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=3600, now=10_700)

        assert first == later

    def test_expiry_lands_on_a_window_boundary(self) -> None:
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=3600, now=10_000)
        params = dict(pair.split("=", 1) for pair in url.partition("?")[2].split("&"))

        assert int(params["exp"]) % 3600 == 0
        assert bucketed_expiry(10_000, 3600) == int(params["exp"])

    def test_url_always_has_at_least_one_full_window_left(self) -> None:
        """The +2-window formula's real job: a URL minted at the very end of a
        window must not hand the caller a near-dead signature."""
        ttl = 3600
        for now in (0, 1, 3599, 3600, 7199, 86_399):
            assert bucketed_expiry(now, ttl) - now >= ttl

    def test_a_later_window_mints_a_different_url(self) -> None:
        """Stability is per-window, not forever — the capability still rotates."""
        first = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=3600, now=10_000)
        next_window = build_signed_url(_IMAGE_PATH, {"variant": "bw"}, ttl_seconds=3600, now=14_400)

        assert first != next_window


# ── Route wiring ────────────────────────────────────────────────────────────


def _reader_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(reader_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


def _fake_db(anime: object | None, dna_version: int = 3) -> MagicMock:
    db = MagicMock()
    db.get = AsyncMock(return_value=anime)
    execute_result = MagicMock()
    execute_result.scalar_one_or_none = MagicMock(return_value=None)
    # `_dna_version`'s query path — set explicitly rather than leaning on
    # MagicMock's default __int__, so the `dna_v` assertions below are testing
    # a real value rather than an accident of the mock.
    execute_result.scalars = MagicMock(
        return_value=MagicMock(first=MagicMock(return_value=dna_version))
    )
    db.execute = AsyncMock(return_value=execute_result)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.commit = AsyncMock()
    return db


class _FakeMangaDexClient:
    def __init__(
        self, feed: list[ChapterFeedEntry], at_home: AtHomeServer | Exception | None = None
    ) -> None:
        self._feed = feed
        self._at_home = at_home

    async def __aenter__(self) -> _FakeMangaDexClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get_chapter_feed(self, manga_id: str) -> list[ChapterFeedEntry]:
        return self._feed

    async def get_at_home_server(self, chapter_id: str) -> AtHomeServer:
        if isinstance(self._at_home, Exception):
            raise self._at_home
        if self._at_home is None:
            raise AssertionError("get_at_home_server called without a configured @Home fixture")
        return self._at_home


def _at_home(pages: int = 2) -> AtHomeServer:
    names = [f"p{i}.png" for i in range(pages)]
    return AtHomeServer(
        base_url="https://cdn.example.org",
        chapter_hash="hash-abc",
        page_filenames=names,
        data_saver_filenames=[f"ds-{n}" for n in names],
    )


class TestPageImageAcceptsSignedUrl:
    def test_signed_url_loads_bytes_with_no_auth_header(self, monkeypatch) -> None:
        """The behaviour the whole experiment rests on: no Authorization
        header, and the bytes still come back — which is what makes a native
        `<img src>` (and, later, an edge cache) able to load this route."""
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        app = _reader_app(_fake_db(SimpleNamespace(external_id="manga-1")))
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw", "chapter_id": "ch-5"})

        response = TestClient(app).get(url)

        assert response.status_code == 200
        assert response.content == b"jpg-bytes"

    def test_unsigned_url_without_header_still_401s(self) -> None:
        app = _reader_app(_fake_db(SimpleNamespace(external_id="manga-1")))
        response = TestClient(app).get(f"{_IMAGE_PATH}?variant=bw&chapter_id=ch-5")
        assert response.status_code == 401

    def test_header_auth_path_unchanged(self, monkeypatch) -> None:
        """Regression guard: the pre-experiment path must keep working, both
        for the benchmark comparison and for `enable_signed_image_urls=false`."""
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        app = _reader_app(_fake_db(SimpleNamespace(external_id="manga-1")))

        response = TestClient(app).get(
            f"{_IMAGE_PATH}?variant=bw&chapter_id=ch-5",
            headers={"Authorization": f"Bearer {create_access_token(user_id='user-1')}"},
        )

        assert response.status_code == 200

    def test_expired_signature_401s(self, monkeypatch) -> None:
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        app = _reader_app(_fake_db(SimpleNamespace(external_id="manga-1")))
        url = build_signed_url(
            _IMAGE_PATH,
            {"variant": "bw", "chapter_id": "ch-5"},
            ttl_seconds=60,
            now=int(time.time()) - 7200,
        )

        response = TestClient(app).get(url)

        assert response.status_code == 401
        assert "expired" in response.json()["detail"].lower()

    def test_tampered_signature_401s(self, monkeypatch) -> None:
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        app = _reader_app(_fake_db(SimpleNamespace(external_id="manga-1")))
        url = build_signed_url(_IMAGE_PATH, {"variant": "bw", "chapter_id": "ch-5"})

        response = TestClient(app).get(url.replace("page/0", "page/1"))

        assert response.status_code == 401


# ── Manifest minting ────────────────────────────────────────────────────────


@pytest.fixture
def settings_override(monkeypatch):
    """Rebuild `Settings` from env overrides, restoring the cache on teardown.

    Same approach as `test_phase3_completion.py`'s fixture — the settings
    singleton is `lru_cache`d, so a flag flip needs a cache clear.
    """

    def _apply(**overrides: object) -> object:
        for key, value in overrides.items():
            monkeypatch.setenv(key.upper(), str(value))
        get_settings.cache_clear()
        return get_settings()

    yield _apply
    get_settings.cache_clear()


def _open_chapter(
    monkeypatch,
    pages: int = 2,
    colorized: bool = False,
    at_home: AtHomeServer | Exception | None = None,
    dna_version: int = 3,
) -> dict:
    anime = SimpleNamespace(external_id="manga-1")
    feed = [ChapterFeedEntry(chapter_id="ch-5", chapter_num="5", page_count=pages)]
    resolved_at_home = _at_home(pages) if at_home is None else at_home
    monkeypatch.setattr(
        reader_module,
        "MangaDexClient",
        lambda *a, **kw: _FakeMangaDexClient(feed, resolved_at_home),
    )
    monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=colorized))
    monkeypatch.setattr(PriorityRouter, "dispatch", MagicMock())

    app = _reader_app(_fake_db(anime, dna_version=dna_version))
    response = TestClient(app).get(
        f"/manga/{_ANIME_ID}/chapter/5",
        headers={"Authorization": f"Bearer {create_access_token(user_id='user-1')}"},
    )
    assert response.status_code == 200
    return response.json()


class TestManifestMintsSignedUrls:
    def test_bw_urls_are_signed_and_verify(self, monkeypatch, settings_override) -> None:
        settings_override(enable_signed_image_urls=True)
        body = _open_chapter(monkeypatch)

        for page in body["pages"]:
            path, _, query = page["bw_url"].partition("?")
            params = dict(pair.split("=", 1) for pair in query.split("&"))
            assert "sig" in params
            assert params["chapter_id"] == "ch-5"
            verify_signed_url(path, params)  # minted URLs verify as-is

    def test_colorized_urls_are_signed_and_verify(self, monkeypatch, settings_override) -> None:
        settings_override(enable_signed_image_urls=True)
        body = _open_chapter(monkeypatch, colorized=True)

        for page in body["pages"]:
            path, _, query = page["colorized_url"].partition("?")
            params = dict(pair.split("=", 1) for pair in query.split("&"))
            assert params["variant"] == "colorized"
            verify_signed_url(path, params)

    def test_each_page_gets_its_own_signature(self, monkeypatch, settings_override) -> None:
        settings_override(enable_signed_image_urls=True)
        body = _open_chapter(monkeypatch, pages=3)

        signatures = {p["bw_url"].split("sig=")[1] for p in body["pages"]}
        assert len(signatures) == 3

    def test_flag_off_emits_unsigned_urls(self, monkeypatch, settings_override) -> None:
        """With the experiment disabled the manifest carries no authorization
        params, so the comparison run exercises the real pre-change path.

        Not asserted as byte-identical to the pre-change string: params are now
        emitted sorted (`chapter_id` before `variant`), which is why each one is
        checked individually. Query-param order carries no meaning to either the
        route or the frontend, both of which read params by name.
        """
        settings_override(enable_signed_image_urls=False)
        body = _open_chapter(monkeypatch)

        for page in body["pages"]:
            assert "sig=" not in page["bw_url"]
            assert "exp=" not in page["bw_url"]
            assert page["bw_url"].startswith(f"/manga/{_ANIME_ID}/chapter/5/page/")
            assert "variant=bw" in page["bw_url"]
            assert "chapter_id=ch-5" in page["bw_url"]


# ── Step B: cache headers, content addressing, no per-image DB query ─────────


def _signed_image_get(
    monkeypatch,
    variant: str = "bw",
    extra_params: dict[str, str] | None = None,
    request_headers: dict[str, str] | None = None,
    content: bytes = b"jpg-bytes",
    db: MagicMock | None = None,
):
    params = {"variant": variant, "chapter_id": "ch-5", "manga_id": "manga-1"}
    if variant == "colorized":
        params = {"variant": variant, "manga_id": "manga-1", "dna_v": "3"}
    params.update(extra_params or {})

    if variant == "colorized":
        monkeypatch.setattr(CacheManager, "get_colorized_page", AsyncMock(return_value=content))
    else:
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=content, content_type="image/jpeg")),
        )

    fake_db = db if db is not None else _fake_db(SimpleNamespace(external_id="manga-1"))
    app = _reader_app(fake_db)
    url = build_signed_url(_IMAGE_PATH, params)
    return TestClient(app).get(url, headers=request_headers or {}), fake_db


class TestCacheHeaders:
    def test_signed_response_is_cacheable_and_immutable(self, monkeypatch) -> None:
        """The actual mechanism that takes repeat views off this origin."""
        response, _ = _signed_image_get(monkeypatch)

        assert response.status_code == 200
        cache_control = response.headers["cache-control"]
        assert "public" in cache_control
        assert "immutable" in cache_control
        assert "max-age=" in cache_control

    def test_max_age_never_outlives_the_signature(self, monkeypatch) -> None:
        """A cached copy must not survive the authorization that fetched it."""
        response, _ = _signed_image_get(monkeypatch)

        max_age = int(response.headers["cache-control"].split("max-age=")[1].split(",")[0])
        signature_life = int(
            build_signed_url(_IMAGE_PATH, {"variant": "bw"}).split("exp=")[1].split("&")[0]
        ) - int(time.time())
        assert 0 < max_age <= signature_life + 1

    def test_etag_is_derived_from_the_bytes(self, monkeypatch) -> None:
        first, _ = _signed_image_get(monkeypatch, content=b"page-one")
        second, _ = _signed_image_get(monkeypatch, content=b"page-two")

        assert first.headers["etag"] != second.headers["etag"]

    def test_matching_etag_returns_304_with_no_body(self, monkeypatch) -> None:
        first, _ = _signed_image_get(monkeypatch)
        etag = first.headers["etag"]

        second, _ = _signed_image_get(monkeypatch, request_headers={"If-None-Match": etag})

        assert second.status_code == 304
        assert second.content == b""

    def test_colorized_responses_are_cacheable_too(self, monkeypatch) -> None:
        response, _ = _signed_image_get(monkeypatch, variant="colorized")

        assert response.status_code == 200
        assert "immutable" in response.headers["cache-control"]

    def test_header_auth_path_gets_an_etag_but_no_cache_control(self, monkeypatch) -> None:
        """An unsigned URL is fetched through JS into an uncacheable blob:, so
        advertising a lifetime would be a claim nothing can act on."""
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        app = _reader_app(_fake_db(SimpleNamespace(external_id="manga-1")))

        response = TestClient(app).get(
            f"{_IMAGE_PATH}?variant=bw&chapter_id=ch-5",
            headers={"Authorization": f"Bearer {create_access_token(user_id='user-1')}"},
        )

        assert response.status_code == 200
        assert "etag" in response.headers
        assert "cache-control" not in response.headers

    def test_flag_off_emits_no_cache_control(self, monkeypatch, settings_override) -> None:
        settings_override(enable_image_cache_headers=False)
        response, _ = _signed_image_get(monkeypatch)

        assert response.status_code == 200
        assert "cache-control" not in response.headers


class TestPerImageDbQueryIsGone:
    def test_signed_url_with_manga_id_never_touches_postgres(self, monkeypatch) -> None:
        """Step B's other half: this query ran once per page (37x on the
        benchmarked chapter) purely to re-derive a value the signature
        already guarantees."""
        db = _fake_db(SimpleNamespace(external_id="manga-1"))

        response, db = _signed_image_get(monkeypatch, db=db)

        assert response.status_code == 200
        db.get.assert_not_called()

    def test_header_auth_still_resolves_from_the_database(self, monkeypatch) -> None:
        """The unsigned path has nothing vouching for manga_id, so it must."""
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        db = _fake_db(SimpleNamespace(external_id="manga-1"))
        app = _reader_app(db)

        response = TestClient(app).get(
            f"{_IMAGE_PATH}?variant=bw&chapter_id=ch-5",
            headers={"Authorization": f"Bearer {create_access_token(user_id='user-1')}"},
        )

        assert response.status_code == 200
        db.get.assert_called_once()

    def test_unsigned_manga_id_param_is_not_trusted(self, monkeypatch) -> None:
        """An attacker-supplied manga_id on an unsigned URL must not bypass the
        database lookup — otherwise the param would be a free-form cache-key
        injection into another series' colorized output."""
        monkeypatch.setattr(
            BWProxyCache,
            "get_or_fetch",
            AsyncMock(return_value=BWPage(content=b"jpg-bytes", content_type="image/jpeg")),
        )
        db = _fake_db(SimpleNamespace(external_id="manga-1"))
        app = _reader_app(db)

        response = TestClient(app).get(
            f"{_IMAGE_PATH}?variant=bw&chapter_id=ch-5&manga_id=someone-elses-manga",
            headers={"Authorization": f"Bearer {create_access_token(user_id='user-1')}"},
        )

        assert response.status_code == 200
        db.get.assert_called_once()


class TestColorizedUrlsAreContentAddressed:
    def test_dna_version_is_in_the_url(self, monkeypatch, settings_override) -> None:
        settings_override(enable_signed_image_urls=True)
        body = _open_chapter(monkeypatch, colorized=True, dna_version=7)

        for page in body["pages"]:
            assert "dna_v=7" in page["colorized_url"]

    def test_bumping_dna_version_changes_the_url(self, monkeypatch, settings_override) -> None:
        """What makes `immutable` honest: re-extracted DNA legitimately changes
        the bytes, so it has to change the URL rather than serve stale."""
        settings_override(enable_signed_image_urls=True)
        before = _open_chapter(monkeypatch, colorized=True, dna_version=1)
        after = _open_chapter(monkeypatch, colorized=True, dna_version=2)

        assert before["pages"][0]["colorized_url"] != after["pages"][0]["colorized_url"]

    def test_signature_covers_dna_version(self, monkeypatch, settings_override) -> None:
        settings_override(enable_signed_image_urls=True)
        body = _open_chapter(monkeypatch, colorized=True, dna_version=7)
        path, _, query = body["pages"][0]["colorized_url"].partition("?")
        params = dict(pair.split("=", 1) for pair in query.split("&"))
        params["dna_v"] = "8"

        with pytest.raises(AuthenticationError, match="Invalid URL signature"):
            verify_signed_url(path, params)


# ── Step C: direct @Home CDN URLs ───────────────────────────────────────────


class TestDirectCdnUrls:
    def test_manifest_includes_direct_at_home_urls(self, monkeypatch, settings_override) -> None:
        """Step C: hand the reader the CDN address MangaDex already gave us,
        instead of re-serving every byte through this origin."""
        settings_override(enable_direct_cdn_urls=True)
        body = _open_chapter(monkeypatch, pages=2)

        assert (
            body["pages"][0]["bw_direct_url"]
            == "https://cdn.example.org/data-saver/hash-abc/ds-p0.png"
        )
        assert (
            body["pages"][1]["bw_direct_url"]
            == "https://cdn.example.org/data-saver/hash-abc/ds-p1.png"
        )

    def test_proxy_url_is_still_sent_as_fallback(self, monkeypatch, settings_override) -> None:
        """@Home assignments are short-lived, so the direct URL can never be
        the only source — a dead CDN node must not mean an unreadable page."""
        settings_override(enable_direct_cdn_urls=True)
        body = _open_chapter(monkeypatch, pages=2)

        for page in body["pages"]:
            assert page["bw_direct_url"] is not None
            assert page["bw_url"].startswith(f"/manga/{_ANIME_ID}/chapter/5/page/")

    def test_at_home_failure_fails_open_to_the_proxy(self, monkeypatch, settings_override) -> None:
        """Fail open (Architecture.md #5): a broken @Home lookup degrades to the
        slower proxy path, it does not break the chapter open."""
        settings_override(enable_direct_cdn_urls=True)
        body = _open_chapter(monkeypatch, pages=2, at_home=RuntimeError("at-home down"))

        for page in body["pages"]:
            assert page["bw_direct_url"] is None
            assert page["bw_url"]  # still readable, just through us

    def test_flag_off_omits_direct_urls(self, monkeypatch, settings_override) -> None:
        settings_override(enable_direct_cdn_urls=False)
        body = _open_chapter(
            monkeypatch, pages=2, at_home=AssertionError("must not call @Home when disabled")
        )

        for page in body["pages"]:
            assert page["bw_direct_url"] is None

    def test_shorter_at_home_manifest_does_not_crash(self, monkeypatch, settings_override) -> None:
        """Defensive: if @Home reports fewer filenames than the feed's
        page_count, the extra pages just lose their direct URL."""
        settings_override(enable_direct_cdn_urls=True)
        body = _open_chapter(monkeypatch, pages=3, at_home=_at_home(pages=2))

        assert body["pages"][0]["bw_direct_url"] is not None
        assert body["pages"][2]["bw_direct_url"] is None
