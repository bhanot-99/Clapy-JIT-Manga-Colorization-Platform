"""tests/unit/test_phase8_completion.py

Targeted tests for Phase 8's P8.6-P8.15 backend work:

  - get_chapter_pages: prev/next chapter adjacency, next_chapter_ready,
    and LookaheadEngine.trigger wiring (P8.7, P8.10).
  - GET/PATCH /manga/{anime_id}/progress — restore + save (P8.9), and the
    optional colorization_mode write-through (P8.8).
  - GET /reading-status — the real Library endpoint (P8.11).
  - The login-triggered dispatch helper, F-5.11 (P8.12) — called directly,
    not through an HTTP auth endpoint (Phase 9 replaced /auth/login with
    Google OAuth; the dispatch logic itself is unchanged).

PRD: F-3.4, F-5.7, F-5.8, F-5.10, F-5.11
Phase: P8 (P8.6-P8.12)
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.config.security import create_access_token
from src.models.reading_status import ReadingStatus
from src.routers import auth as auth_module
from src.routers import library as library_module
from src.routers import reader as reader_module
from src.routers.library import router as library_router
from src.routers.reader import (
    _adjacent_chapters,
    _as_upcoming_chapters,
    _next_chapter_ready,
    _resolve_chapter,
)
from src.routers.reader import router as reader_router
from src.services.cache_manager import CacheManager
from src.services.lookahead_engine import LookaheadEngine, LookaheadTriggerResult
from src.services.mangadex_client import ChapterFeedEntry
from src.services.priority_router import PriorityRouter

_FEED = [
    ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=2),
    ChapterFeedEntry(chapter_id="ch-2", chapter_num="2", page_count=2),
    ChapterFeedEntry(chapter_id="ch-3", chapter_num="3", page_count=2),
]


# ── Pure helpers: _adjacent_chapters / _as_upcoming_chapters / _next_chapter_ready ──


class TestAdjacentChapters:
    def test_middle_chapter_has_both_neighbors(self) -> None:
        assert _adjacent_chapters(_FEED, "2") == ("1", "3")

    def test_first_chapter_has_no_prev(self) -> None:
        assert _adjacent_chapters(_FEED, "1") == (None, "2")

    def test_last_chapter_has_no_next(self) -> None:
        assert _adjacent_chapters(_FEED, "3") == ("2", None)

    def test_unknown_chapter_returns_none_none(self) -> None:
        assert _adjacent_chapters(_FEED, "99") == (None, None)


class TestAsUpcomingChapters:
    def test_skips_non_integer_chapter_labels(self) -> None:
        feed = [
            ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=5),
            ChapterFeedEntry(chapter_id="ch-1.5", chapter_num="1.5", page_count=3),
            ChapterFeedEntry(chapter_id="ch-2", chapter_num="2", page_count=5),
        ]
        upcoming = _as_upcoming_chapters(feed)
        assert [u.chapter_num for u in upcoming] == [1, 2]


class TestResolveChapterPrefersRealPages:
    """Regression test (found live, Session 26): MangaDex commonly lists more
    than one entry for the same chapter number, and some are external-link
    releases with page_count=0 — picking the first list match can silently
    resolve to a chapter with zero real pages."""

    @pytest.mark.asyncio
    async def test_prefers_the_entry_with_real_pages_over_an_external_duplicate(self) -> None:
        feed = [
            ChapterFeedEntry(chapter_id="ch-1-external", chapter_num="1", page_count=0),
            ChapterFeedEntry(chapter_id="ch-1-real", chapter_num="1", page_count=42),
        ]
        client = _FakeMangaDexClient(feed)

        _returned_feed, entry = await _resolve_chapter(client, "manga-1", "1")

        assert entry.chapter_id == "ch-1-real"
        assert entry.page_count == 42

    @pytest.mark.asyncio
    async def test_raises_404_when_only_an_external_entry_exists(self) -> None:
        """Found live (Session 28, against a real MangaDex title): when
        *every* duplicate for a chapter number is external-link-only,
        resolving to the 0-page entry left the frontend with no way to
        distinguish "no real pages" from "still loading," which combined
        with a separate frontend fallback bug to render infinite fake
        placeholder pages. Raising 404 here is the honest failure mode."""
        feed = [ChapterFeedEntry(chapter_id="ch-1-external", chapter_num="1", page_count=0)]
        client = _FakeMangaDexClient(feed)

        with pytest.raises(HTTPException) as exc_info:
            await _resolve_chapter(client, "manga-1", "1")
        assert exc_info.value.status_code == 404


class TestNextChapterReady:
    @pytest.mark.asyncio
    async def test_none_entry_is_not_ready(self) -> None:
        assert await _next_chapter_ready(CacheManager(), "manga-1", None) is False

    @pytest.mark.asyncio
    async def test_ready_only_when_every_page_cached(self, monkeypatch) -> None:
        entry = ChapterFeedEntry(chapter_id="ch-2", chapter_num="2", page_count=2)
        calls = {"0": True, "1": False}
        monkeypatch.setattr(
            CacheManager,
            "exists_colorized_page",
            AsyncMock(side_effect=lambda _m, _c, p: calls[p]),
        )
        assert await _next_chapter_ready(CacheManager(), "manga-1", entry) is False

        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=True))
        assert await _next_chapter_ready(CacheManager(), "manga-1", entry) is True


# ── get_chapter_pages: adjacency + lookahead wiring ──────────────────────────


class _FakeMangaDexClient:
    def __init__(self, feed: list[ChapterFeedEntry]) -> None:
        self._feed = feed

    async def __aenter__(self) -> _FakeMangaDexClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get_chapter_feed(self, manga_id: str) -> list[ChapterFeedEntry]:
        return self._feed


def _reader_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(reader_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


def _fake_reader_db(anime: object | None) -> MagicMock:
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


class TestChapterAdjacencyAndLookahead:
    def test_response_includes_prev_next_and_triggers_lookahead(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        monkeypatch.setattr(
            reader_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient(_FEED)
        )
        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=True))
        monkeypatch.setattr(PriorityRouter, "dispatch", MagicMock())

        trigger_mock = AsyncMock(
            return_value=LookaheadTriggerResult(
                dispatched=[3], skipped_in_flight=[], skipped_bw_mode=False
            )
        )
        monkeypatch.setattr(LookaheadEngine, "trigger", trigger_mock)

        app = _reader_app(_fake_reader_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/2", headers=_auth_header()
        )

        assert response.status_code == 200
        body = response.json()
        assert body["prev_chapter"] == "1"
        assert body["next_chapter"] == "3"
        assert body["next_chapter_ready"] is True  # exists_colorized_page mocked True for all pages
        trigger_mock.assert_awaited_once()
        assert trigger_mock.call_args.kwargs["current_chapter_num"] == 2
        # _as_upcoming_chapters converts the whole feed; filtering to "> current"
        # is LookaheadEngine.build_plan's own job (already tested in Phase 5),
        # not something the route needs to do before calling trigger().
        assert [c.chapter_num for c in trigger_mock.call_args.kwargs["available_chapters"]] == [
            1,
            2,
            3,
        ]

    def test_last_chapter_has_no_next_and_lookahead_still_runs(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        monkeypatch.setattr(
            reader_module, "MangaDexClient", lambda *a, **kw: _FakeMangaDexClient(_FEED)
        )
        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=True))
        monkeypatch.setattr(PriorityRouter, "dispatch", MagicMock())
        trigger_mock = AsyncMock(
            return_value=LookaheadTriggerResult(
                dispatched=[], skipped_in_flight=[], skipped_bw_mode=False
            )
        )
        monkeypatch.setattr(LookaheadEngine, "trigger", trigger_mock)

        app = _reader_app(_fake_reader_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/chapter/3", headers=_auth_header()
        )

        assert response.status_code == 200
        body = response.json()
        assert body["next_chapter"] is None
        assert body["next_chapter_ready"] is False
        trigger_mock.assert_awaited_once()


# ── Progress: GET/PATCH /manga/{anime_id}/progress ───────────────────────────


class TestProgressRoutes:
    def test_get_progress_defaults_when_no_row(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        app = _reader_app(_fake_reader_db(anime))
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/progress", headers=_auth_header()
        )
        assert response.status_code == 200
        assert response.json() == {"chapter": None, "page": None, "colorization_mode": "auto"}

    def test_get_progress_returns_existing_row(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        db = _fake_reader_db(anime)
        row = ReadingStatus(
            user_id="user-1",
            manga_id="manga-1",
            current_chapter="4",
            current_page=7,
            colorization_mode="bw",
        )
        db.execute.return_value.scalar_one_or_none = MagicMock(return_value=row)

        app = _reader_app(db)
        response = TestClient(app).get(
            "/manga/00000000-0000-0000-0000-000000000001/progress", headers=_auth_header()
        )
        assert response.status_code == 200
        assert response.json() == {"chapter": "4", "page": 7, "colorization_mode": "bw"}

    def test_patch_progress_creates_row_when_none_exists(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        app = _reader_app(_fake_reader_db(anime))
        response = TestClient(app).patch(
            "/manga/00000000-0000-0000-0000-000000000001/progress",
            json={"chapter": "5", "page": 3},
            headers=_auth_header(),
        )
        assert response.status_code == 200
        body = response.json()
        assert body["chapter"] == "5"
        assert body["page"] == 3
        assert body["colorization_mode"] == "auto"

    def test_patch_progress_updates_existing_row_and_mode(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        db = _fake_reader_db(anime)
        row = ReadingStatus(
            user_id="user-1",
            manga_id="manga-1",
            current_chapter="1",
            current_page=0,
            colorization_mode="auto",
        )
        db.execute.return_value.scalar_one_or_none = MagicMock(return_value=row)

        app = _reader_app(db)
        response = TestClient(app).patch(
            "/manga/00000000-0000-0000-0000-000000000001/progress",
            json={"chapter": "5", "page": 9, "colorization_mode": "bw"},
            headers=_auth_header(),
        )
        assert response.status_code == 200
        body = response.json()
        assert body == {"chapter": "5", "page": 9, "colorization_mode": "bw"}
        assert row.current_chapter == "5"
        assert row.current_page == 9
        assert row.colorization_mode == "bw"

    def test_patch_progress_omitted_mode_leaves_existing_mode_untouched(self, monkeypatch) -> None:
        anime = SimpleNamespace(external_id="manga-1")
        db = _fake_reader_db(anime)
        row = ReadingStatus(
            user_id="user-1",
            manga_id="manga-1",
            current_chapter="1",
            current_page=0,
            colorization_mode="manual",
        )
        db.execute.return_value.scalar_one_or_none = MagicMock(return_value=row)

        app = _reader_app(db)
        response = TestClient(app).patch(
            "/manga/00000000-0000-0000-0000-000000000001/progress",
            json={"chapter": "2", "page": 1},
            headers=_auth_header(),
        )
        assert response.status_code == 200
        assert response.json()["colorization_mode"] == "manual"


# ── Library: GET /reading-status ─────────────────────────────────────────────


def _library_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(library_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


class TestLibraryRoute:
    def test_requires_authentication(self) -> None:
        db = MagicMock()
        app = _library_app(db)
        response = TestClient(app).get("/reading-status")
        assert response.status_code == 401

    def test_derives_ready_live_and_bw_status(self, monkeypatch) -> None:
        rows = [
            ReadingStatus(  # will be "ready" -- current page already cached
                user_id="user-1",
                manga_id="manga-ready",
                current_chapter="1",
                current_page=0,
                colorization_mode="auto",
            ),
            ReadingStatus(  # will be "live" -- current page not cached
                user_id="user-1",
                manga_id="manga-live",
                current_chapter="1",
                current_page=0,
                colorization_mode="auto",
            ),
            ReadingStatus(  # explicit bw mode, no cache check needed
                user_id="user-1",
                manga_id="manga-bw",
                current_chapter="1",
                current_page=0,
                colorization_mode="bw",
            ),
        ]
        animes = {
            "manga-ready": SimpleNamespace(
                id="anime-ready", title="Ready Series", cover_url=None, episode_count=10
            ),
            "manga-live": SimpleNamespace(
                id="anime-live", title="Live Series", cover_url=None, episode_count=10
            ),
            "manga-bw": SimpleNamespace(
                id="anime-bw", title="BW Series", cover_url=None, episode_count=10
            ),
        }

        db = MagicMock()

        def _execute(stmt):
            result = MagicMock()
            # First call: the reading_status select. Subsequent calls: anime_metadata selects.
            if not hasattr(_execute, "called"):
                _execute.called = True
                result.scalars.return_value.all.return_value = rows
            else:
                # crude but sufficient: match by inspecting the compiled where clause value
                manga_id = stmt.compile().params.get("external_id_1")
                result.scalar_one_or_none.return_value = animes.get(manga_id)
            return result

        db.execute = AsyncMock(side_effect=_execute)

        monkeypatch.setattr(
            library_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(
                [ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=1)]
            ),
        )

        async def _exists(manga_id: str, chapter: str, page: str) -> bool:
            return manga_id == "manga-ready"

        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(side_effect=_exists))

        app = _library_app(db)
        response = TestClient(app).get("/reading-status", headers=_auth_header())

        assert response.status_code == 200
        by_manga = {e["manga"]["id"]: e["status"] for e in response.json()}
        assert by_manga == {"anime-ready": "ready", "anime-live": "live", "anime-bw": "bw"}


# ── Login-triggered dispatch (F-5.11) ────────────────────────────────────────
# Phase 9 moved the *trigger* from /auth/login (email/password, now removed)
# to /auth/google/callback — the dispatch logic itself
# (`_dispatch_in_progress_series`) is unchanged, so these call it directly
# rather than standing up a whole Google OAuth handshake just to reach it.


class TestLoginTriggeredDispatch:
    @pytest.mark.asyncio
    async def test_dispatches_uncached_in_progress_series(self, monkeypatch) -> None:
        row = ReadingStatus(
            user_id="user-1",
            manga_id="manga-1",
            current_chapter="1",
            current_page=0,
            colorization_mode="auto",
        )
        anime = SimpleNamespace(id="anime-1", external_id="manga-1")

        db = MagicMock()
        reading_status_result = MagicMock()
        reading_status_result.scalars.return_value.all.return_value = [row]
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = anime
        db.execute = AsyncMock(side_effect=[reading_status_result, anime_result])

        monkeypatch.setattr(
            auth_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(
                [ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=3)]
            ),
        )
        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=False))
        dispatch_mock = MagicMock()
        monkeypatch.setattr(PriorityRouter, "dispatch", dispatch_mock)

        await auth_module._dispatch_in_progress_series(db, "user-1")

        dispatch_mock.assert_called_once()
        assert dispatch_mock.call_args.kwargs["requesting_user_id"] == "user-1"
        assert dispatch_mock.call_args.kwargs["anime_id"] == "anime-1"

    @pytest.mark.asyncio
    async def test_skips_bw_mode_series(self, monkeypatch) -> None:
        row = ReadingStatus(
            user_id="user-2",
            manga_id="manga-1",
            current_chapter="1",
            current_page=0,
            colorization_mode="bw",
        )
        db = MagicMock()
        reading_status_result = MagicMock()
        reading_status_result.scalars.return_value.all.return_value = [row]
        db.execute = AsyncMock(return_value=reading_status_result)

        dispatch_mock = MagicMock()
        monkeypatch.setattr(PriorityRouter, "dispatch", dispatch_mock)

        await auth_module._dispatch_in_progress_series(db, "user-2")
        dispatch_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_already_cached_series(self, monkeypatch) -> None:
        row = ReadingStatus(
            user_id="user-3",
            manga_id="manga-1",
            current_chapter="1",
            current_page=0,
            colorization_mode="auto",
        )
        anime = SimpleNamespace(id="anime-1", external_id="manga-1")
        db = MagicMock()
        reading_status_result = MagicMock()
        reading_status_result.scalars.return_value.all.return_value = [row]
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = anime
        db.execute = AsyncMock(side_effect=[reading_status_result, anime_result])

        monkeypatch.setattr(
            auth_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(
                [ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=3)]
            ),
        )
        monkeypatch.setattr(CacheManager, "exists_colorized_page", AsyncMock(return_value=True))
        dispatch_mock = MagicMock()
        monkeypatch.setattr(PriorityRouter, "dispatch", dispatch_mock)

        await auth_module._dispatch_in_progress_series(db, "user-3")
        dispatch_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_reading_status_rows_is_a_no_op(self, monkeypatch) -> None:
        db = MagicMock()
        empty_result = MagicMock()
        empty_result.scalars.return_value.all.return_value = []
        db.execute = AsyncMock(return_value=empty_result)
        dispatch_mock = MagicMock()
        monkeypatch.setattr(PriorityRouter, "dispatch", dispatch_mock)

        await auth_module._dispatch_in_progress_series(db, "user-4")
        dispatch_mock.assert_not_called()
