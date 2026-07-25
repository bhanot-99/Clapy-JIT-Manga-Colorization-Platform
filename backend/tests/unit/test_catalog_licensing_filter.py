"""tests/unit/test_catalog_licensing_filter.py

Targeted tests for the MangaDex "licensed title" filtering fix:

  - `readable_chapter_count` — the shared helper (mangadex_client.py)
    that counts chapters with at least one real hosted page, applying
    `routers/reader.py`'s existing richest-duplicate-wins rule across a
    whole feed instead of one chapter.
  - `GET /manga/detail/{id}` — chapter_count now reflects real hosted
    chapters, not a raw count of every listed (possibly licensed-only)
    entry.
  - `GET /manga` — titles with zero real hosted chapters are excluded
    from Browse instead of showing up as if they were readable; a
    per-title readability check that itself errors fails open (keeps
    the title) rather than breaking the whole listing.

PRD: F-5.6
Phase: fix/mangadex-unhosted-titles-filter
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.routers import catalog as catalog_module
from src.routers.catalog import router as catalog_router
from src.services.mangadex_client import ChapterFeedEntry, MangaListEntry, readable_chapter_count
from src.utils.exceptions import ExternalAPIError

# ── readable_chapter_count ───────────────────────────────────────────────────


class TestReadableChapterCount:
    def test_empty_feed_is_zero(self) -> None:
        assert readable_chapter_count([]) == 0

    def test_all_licensed_only_is_zero(self) -> None:
        feed = [
            ChapterFeedEntry(chapter_id="a", chapter_num="1", page_count=0),
            ChapterFeedEntry(chapter_id="b", chapter_num="2", page_count=0),
        ]
        assert readable_chapter_count(feed) == 0

    def test_counts_only_chapters_with_real_pages(self) -> None:
        feed = [
            ChapterFeedEntry(chapter_id="a", chapter_num="1", page_count=18),
            ChapterFeedEntry(chapter_id="b", chapter_num="2", page_count=0),
            ChapterFeedEntry(chapter_id="c", chapter_num="3", page_count=20),
        ]
        assert readable_chapter_count(feed) == 2

    def test_duplicate_chapter_number_richest_wins(self) -> None:
        # Same chapter number twice — one licensed-only release (0 pages),
        # one real scanlation release. Should still count as one readable
        # chapter, not be dragged down to unreadable by the 0-page duplicate.
        feed = [
            ChapterFeedEntry(chapter_id="official", chapter_num="1", page_count=0),
            ChapterFeedEntry(chapter_id="scanlation", chapter_num="1", page_count=20),
        ]
        assert readable_chapter_count(feed) == 1


# ── GET /manga/detail/{id} — honest chapter_count ────────────────────────────


def _catalog_app(fake_db: object) -> FastAPI:
    app = FastAPI()
    app.include_router(catalog_router)

    async def _override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_get_db
    return app


class _FakeMangaDexClient:
    """Single-entry fake — mirrors test_phase9.py's own, for the detail route."""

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
    cover_url=None,
    mal_id=None,
)


class TestDetailChapterCountIsHonest:
    def test_licensed_only_chapters_not_counted(self, monkeypatch) -> None:
        # 24 listed entries, all licensed-only (0 real pages) — the old
        # `len(feed)` would have reported "24 chapters" with nothing real
        # to read behind any of them.
        feed = [
            ChapterFeedEntry(chapter_id=f"ch-{i}", chapter_num=str(i), page_count=0)
            for i in range(24)
        ]
        monkeypatch.setattr(
            catalog_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(_ENTRY, feed=feed),
        )
        db = MagicMock()
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = None
        db.execute = AsyncMock(return_value=anime_result)
        db.add = MagicMock()
        db.commit = AsyncMock()

        async def _refresh(obj):
            obj.id = "22222222-2222-2222-2222-222222222222"

        db.refresh = AsyncMock(side_effect=_refresh)

        app = _catalog_app(db)
        response = TestClient(app).get("/manga/detail/manga-uuid-1")
        assert response.status_code == 200
        assert response.json()["chapter_count"] == 0

    def test_mixed_licensed_and_real_chapters_counts_only_real(self, monkeypatch) -> None:
        feed = [
            ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=18),
            ChapterFeedEntry(chapter_id="ch-2", chapter_num="2", page_count=0),
            ChapterFeedEntry(chapter_id="ch-3", chapter_num="3", page_count=20),
        ]
        monkeypatch.setattr(
            catalog_module,
            "MangaDexClient",
            lambda *a, **kw: _FakeMangaDexClient(_ENTRY, feed=feed),
        )
        db = MagicMock()
        anime_result = MagicMock()
        anime_result.scalar_one_or_none.return_value = None
        db.execute = AsyncMock(return_value=anime_result)
        db.add = MagicMock()
        db.commit = AsyncMock()

        async def _refresh(obj):
            obj.id = "22222222-2222-2222-2222-222222222222"

        db.refresh = AsyncMock(side_effect=_refresh)

        app = _catalog_app(db)
        response = TestClient(app).get("/manga/detail/manga-uuid-1")
        assert response.status_code == 200
        assert response.json()["chapter_count"] == 2


# ── GET /manga — Browse excludes licensed-only titles ────────────────────────


class _MultiFakeMangaDexClient:
    """Multi-entry fake supporting a per-title `get_chapter_feed`, so the
    Browse-list readability filter (unlike the single-entry detail fakes
    above) can be exercised across several titles at once."""

    def __init__(
        self,
        entries: list[MangaListEntry],
        feeds: dict[str, list[ChapterFeedEntry]] | None = None,
        raise_for: set[str] | None = None,
    ) -> None:
        self._entries = entries
        self._feeds = feeds or {}
        self._raise_for = raise_for or set()

    async def __aenter__(self) -> _MultiFakeMangaDexClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get_popular(self, limit: int = 50, query: str | None = None):
        return self._entries

    async def get_chapter_feed(self, manga_id: str) -> list[ChapterFeedEntry]:
        if manga_id in self._raise_for:
            raise ExternalAPIError("MangaDex hiccup")
        return self._feeds.get(manga_id, [])


def _entry(external_id: str, title: str) -> MangaListEntry:
    return MangaListEntry(
        external_id=external_id,
        title=title,
        synopsis=None,
        status="ongoing",
        cover_url=None,
        mal_id=None,
    )


class TestCatalogListExcludesLicensedOnlyTitles:
    def test_licensed_only_title_is_excluded(self, monkeypatch) -> None:
        readable = _entry("readable-1", "Readable Manga")
        licensed = _entry("licensed-1", "Licensed Only Manga")
        monkeypatch.setattr(
            catalog_module,
            "MangaDexClient",
            lambda *a, **kw: _MultiFakeMangaDexClient(
                [readable, licensed],
                feeds={
                    "readable-1": [
                        ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=18)
                    ],
                    "licensed-1": [
                        ChapterFeedEntry(chapter_id="ch-1", chapter_num="1", page_count=0)
                    ],
                },
            ),
        )
        app = _catalog_app(MagicMock())
        response = TestClient(app).get("/manga?limit=10")
        assert response.status_code == 200
        ids = [row["id"] for row in response.json()]
        assert ids == ["readable-1"]

    def test_readability_check_failure_fails_open(self, monkeypatch) -> None:
        # A MangaDex error while checking one title's feed shouldn't hide
        # it — architecture.md's fail-open principle: better to
        # occasionally show a bad title than break Browse under load.
        flaky = _entry("flaky-1", "Flaky Check Manga")
        monkeypatch.setattr(
            catalog_module,
            "MangaDexClient",
            lambda *a, **kw: _MultiFakeMangaDexClient([flaky], raise_for={"flaky-1"}),
        )
        app = _catalog_app(MagicMock())
        response = TestClient(app).get("/manga?limit=10")
        assert response.status_code == 200
        ids = [row["id"] for row in response.json()]
        assert ids == ["flaky-1"]

    def test_default_limit_is_twenty_four(self, monkeypatch) -> None:
        calls: list[int] = []

        class _RecordingClient(_MultiFakeMangaDexClient):
            async def get_popular(self, limit: int = 50, query: str | None = None):
                calls.append(limit)
                return await super().get_popular(limit=limit, query=query)

        monkeypatch.setattr(catalog_module, "MangaDexClient", lambda *a, **kw: _RecordingClient([]))
        app = _catalog_app(MagicMock())
        response = TestClient(app).get("/manga")
        assert response.status_code == 200
        assert calls == [24]
