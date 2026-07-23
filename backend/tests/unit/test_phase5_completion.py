"""tests/unit/test_phase5_completion.py

P5.5-P5.9 — Targeted tests closing out Task Queue, Priority Routing, &
Lookahead:
  - PriorityRouter: high/low queue resolution from a reading-progress hint,
    and dispatch wiring onto colorize_page (P5.5).
  - DLQ persistence: both colorize_page and enqueue_lookahead_chapter
    persist celery_jobs.status="failed" with the error message on final
    retry exhaustion (P5.6 — colorize_page's half was already covered by
    test_phase5_partial.py; this file adds the lookahead half and an
    explicit DLQ-framed re-check of both).
  - CacheManager: key pattern, SETEX TTL/bytes, get/exists (P5.7).
  - Per-queue concurrency settings (P5.8).

PRD: F-3.5, F-3.6, F-4.1, F-3.1
Phase: P5.5-P5.9
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.celery_app.tasks import colorization as colorization_task
from src.celery_app.tasks import lookahead as lookahead_task
from src.config.settings import get_settings
from src.models.celery_jobs import CeleryJob
from src.models.reading_status import ReadingStatus
from src.services import cache_manager as cache_manager_module
from src.services.cache_manager import CacheManager
from src.services.priority_router import PriorityRouter

# ── Shared fakes / fixtures ─────────────────────────────────────────────────


class _FakeAsyncSessionCM:
    """Minimal async context manager wrapping a pre-built fake session."""

    def __init__(self, session: object) -> None:
        self._session = session

    async def __aenter__(self) -> object:
        return self._session

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


def _session_factory(session: object):
    """Build a ``get_async_session()``-compatible factory around *session*."""
    return lambda: _FakeAsyncSessionCM(session)


def _reading_status(current_chapter: str | None) -> ReadingStatus:
    return ReadingStatus(
        user_id="user-1",
        manga_id="manga-1",
        current_chapter=current_chapter,
        current_page=1,
        colorization_mode="auto",
    )


# ── P5.5 — PriorityRouter ─────────────────────────────────────────────────


class TestPriorityRouterResolveQueue:
    def test_matching_chapter_is_high(self):
        assert PriorityRouter.resolve_queue(current_chapter="5", target_chapter="5") == "high"

    def test_different_chapter_is_low(self):
        assert PriorityRouter.resolve_queue(current_chapter="5", target_chapter="9") == "low"

    def test_no_prior_history_is_high(self):
        assert PriorityRouter.resolve_queue(current_chapter=None, target_chapter="1") == "high"


class TestPriorityRouterDispatch:
    def test_dispatches_colorize_page_on_resolved_queue(self, monkeypatch):
        mock_apply_async = MagicMock()
        monkeypatch.setattr(
            "src.services.priority_router.colorize_page.apply_async", mock_apply_async
        )
        router = PriorityRouter()

        router.dispatch(
            anime_id="anime-1",
            manga_id="manga-1",
            chapter_id="chapter-9",
            chapter="9",
            page="1",
            page_index=0,
            reading_status=_reading_status(current_chapter="5"),
        )

        mock_apply_async.assert_called_once_with(
            kwargs={
                "anime_id": "anime-1",
                "manga_id": "manga-1",
                "chapter_id": "chapter-9",
                "chapter": "9",
                "page": "1",
                "page_index": 0,
                "requesting_user_id": None,
            },
            queue="low",
            headers={},  # P6.10: dispatch_headers() propagates request_id when present
        )

    def test_dispatches_on_high_for_current_chapter(self, monkeypatch):
        mock_apply_async = MagicMock()
        monkeypatch.setattr(
            "src.services.priority_router.colorize_page.apply_async", mock_apply_async
        )
        router = PriorityRouter()

        router.dispatch(
            anime_id="anime-1",
            manga_id="manga-1",
            chapter_id="chapter-5",
            chapter="5",
            page="1",
            page_index=0,
            reading_status=_reading_status(current_chapter="5"),
        )

        assert mock_apply_async.call_args.kwargs["queue"] == "high"


# ── P5.7 — CacheManager ──────────────────────────────────────────────────


class TestCacheManager:
    def test_build_key_pattern(self):
        assert CacheManager.build_key("manga-1", "5", "1") == "color:manga-1:5:1"

    @pytest.mark.asyncio
    async def test_set_colorized_page_writes_setex_with_ttl(self, monkeypatch):
        fake_client = MagicMock()
        fake_client.setex = AsyncMock()
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        cache = CacheManager(ttl_seconds=123)
        key = await cache.set_colorized_page("manga-1", "5", "1", b"webp-bytes")

        assert key == "color:manga-1:5:1"
        fake_client.setex.assert_awaited_once_with("color:manga-1:5:1", 123, b"webp-bytes")
        fake_client.aclose.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_colorized_page_hit(self, monkeypatch):
        fake_client = MagicMock()
        fake_client.get = AsyncMock(return_value=b"cached-bytes")
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        result = await CacheManager().get_colorized_page("manga-1", "5", "1")

        assert result == b"cached-bytes"

    @pytest.mark.asyncio
    async def test_get_colorized_page_miss(self, monkeypatch):
        fake_client = MagicMock()
        fake_client.get = AsyncMock(return_value=None)
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        result = await CacheManager().get_colorized_page("manga-1", "5", "1")

        assert result is None

    @pytest.mark.asyncio
    async def test_exists_colorized_page(self, monkeypatch):
        fake_client = MagicMock()
        fake_client.exists = AsyncMock(return_value=1)
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        assert await CacheManager().exists_colorized_page("manga-1", "5", "1") is True


# ── P5.6/P5.9 — DLQ persistence ──────────────────────────────────────────


class TestDlqPersistence:
    """F-3.5: max-retries-exhausted tasks persist celery_jobs.status='failed'
    with the error captured, for both colorize_page and
    enqueue_lookahead_chapter (mirroring dna_extraction.py's P3.8 pattern)."""

    @pytest.mark.asyncio
    async def test_colorize_page_final_failure_persists_failed_status(self, monkeypatch):
        job = CeleryJob(celery_task_id="cp-dlq-1", task_name="x", queue="high")
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: job))
        session.commit = AsyncMock()
        session.add = MagicMock()
        monkeypatch.setattr(
            colorization_task, "get_async_session", lambda: _session_factory(session)
        )

        await colorization_task._record_attempt_failure(
            celery_task_id="cp-dlq-1",
            anime_id="anime-1",
            manga_id="manga-1",
            chapter="5",
            page="1",
            exc=RuntimeError("gpu exploded"),
            is_final=True,
        )

        assert job.status == "failed"
        assert job.error_msg is not None and "gpu exploded" in job.error_msg
        assert job.finished_at is not None

    @pytest.mark.asyncio
    async def test_enqueue_lookahead_chapter_final_failure_persists_failed_status(
        self, monkeypatch
    ):
        job = CeleryJob(celery_task_id="lh-dlq-1", task_name="x", queue="low")
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: job))
        session.commit = AsyncMock()
        monkeypatch.setattr(lookahead_task, "get_async_session", lambda: _session_factory(session))

        await lookahead_task._record_attempt_failure(
            celery_task_id="lh-dlq-1",
            exc=RuntimeError("mangadex unreachable"),
            is_final=True,
        )

        assert job.status == "failed"
        assert job.error_msg is not None and "mangadex unreachable" in job.error_msg
        assert job.finished_at is not None

    @pytest.mark.asyncio
    async def test_enqueue_lookahead_chapter_non_final_failure_stays_started(self, monkeypatch):
        job = CeleryJob(celery_task_id="lh-dlq-2", task_name="x", queue="low")
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: job))
        session.commit = AsyncMock()
        monkeypatch.setattr(lookahead_task, "get_async_session", lambda: _session_factory(session))

        await lookahead_task._record_attempt_failure(
            celery_task_id="lh-dlq-2",
            exc=RuntimeError("transient"),
            is_final=False,
        )

        assert job.status == "started"
        assert job.finished_at is None


# ── P5.8 — Per-queue concurrency settings ────────────────────────────────


class TestQueueConcurrencySettings:
    def test_defaults_match_architecture_70_30_split(self):
        settings = get_settings()
        assert settings.celery_high_queue_concurrency == 4
        assert settings.celery_low_queue_concurrency == 2
        assert settings.celery_extraction_queue_concurrency == 1
        assert settings.celery_high_queue_concurrency > settings.celery_low_queue_concurrency
