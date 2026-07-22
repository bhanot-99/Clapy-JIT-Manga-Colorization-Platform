"""tests/unit/test_phase6_latency_and_load.py

P6.15-P6.16 — End-to-end latency and concurrency tests for the
colorization task, using the same fully-faked-services pattern already
established in test_phase5_partial.py's TestRunColorizationFullFlow and
test_phase4_completion.py's TestFullPipelineOnOnePage (fake MangaDex fetch,
fake DB session, fake Redis; every non-model pipeline stage is real).

Scope note: no real SDXL/ControlNet weights or live GPU are exercised here
-- that's Open Issue #11 (never run against real weights, no GPU tier
decided for it yet). What these tests validate is the orchestration
overhead around the model call: DB bookkeeping, MangaDex fetch/decode,
panel/text/screentone stages, encoding, and Redis caching all complete
quickly and correctly, sequentially (P6.15, 10-page chapter) and
concurrently (P6.16, 50 simultaneous "chapter opens"). The real
3-15s/page diffusion latency (Architecture.md §3) and a true 50-concurrent-
HTTP-request load test both require a live GPU + a real HTTP endpoint that
calls colorize_page -- the latter doesn't exist yet (Phase 8, Reader UX &
Colorization Integration), so this is the honest, currently-buildable
substitute, not a replacement for running the real thing once both exist.

PRD: F-3.1, F-2.1
Phase: P6.15, P6.16
"""

from __future__ import annotations

import asyncio
import time
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.celery_app.tasks import colorization as colorization_task
from src.models.anime_dna import AnimeDNA
from src.models.celery_jobs import CeleryJob
from src.services import cache_manager as cache_manager_module
from tests.unit.test_phase5_partial import (
    _fake_pipeline,
    _FakeMangaDexClient,
    _session_factory,
    _style_vector,
)

_CHAPTER_PAGE_COUNT = 10
_CONCURRENT_CHAPTER_OPENS = 50


def _install_fakes(monkeypatch, tmp_path) -> None:
    """Wire the same fakes TestRunColorizationFullFlow uses, for reuse here."""
    metadata = _style_vector()
    style_path = tmp_path / "style_vector.json"
    style_path.write_text(metadata.model_dump_json())

    dna_record = MagicMock(spec=AnimeDNA)
    dna_record.style_vector_path = str(style_path)
    dna_record.lora_path = None
    dna_record.id = uuid.uuid4()

    def _new_session() -> MagicMock:
        job = CeleryJob(celery_task_id="task", task_name="x", queue="high", started_at=None)
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
        session.flush = AsyncMock()
        session.refresh = AsyncMock()
        session.commit = AsyncMock()
        session.get = AsyncMock(return_value=job)
        session.add = MagicMock()
        return session

    monkeypatch.setattr(
        colorization_task, "get_async_session", lambda: _session_factory(_new_session())
    )
    monkeypatch.setattr(
        colorization_task.DNAPersistence, "get_latest", AsyncMock(return_value=dna_record)
    )
    monkeypatch.setattr(colorization_task, "_build_pipeline", _fake_pipeline)
    monkeypatch.setattr(colorization_task, "MangaDexClient", _FakeMangaDexClient)

    fake_redis = MagicMock()
    fake_redis.setex = AsyncMock()
    fake_redis.aclose = AsyncMock()
    monkeypatch.setattr(
        cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_redis)
    )


# ── P6.15 — 10-page chapter latency ──────────────────────────────────────────


class TestTenPageChapterLatency:
    @pytest.mark.asyncio
    async def test_ten_pages_complete_well_under_30_seconds(self, tmp_path, monkeypatch):
        _install_fakes(monkeypatch, tmp_path)

        started = time.monotonic()
        for page_index in range(_CHAPTER_PAGE_COUNT):
            result = await colorization_task._run_colorization(
                celery_task_id=f"task-{page_index}",
                anime_id=str(uuid.uuid4()),
                manga_id="manga-1",
                chapter_id="chapter-uuid",
                chapter="5",
                page=str(page_index + 1),
                page_index=page_index,
                attempt=0,
            )
            assert result["size_bytes"] > 0
        elapsed = time.monotonic() - started

        # phases.md's real target (10-page chapter < 30s) is GPU-latency-bound
        # (Open Issue #11) and unverifiable here; this is a much tighter bound
        # on the orchestration overhead alone, so a real regression (e.g. an
        # accidental synchronous DB call) still fails this test long before
        # anyone gets near the 30s SLA.
        assert elapsed < 5.0, f"10 pages of orchestration overhead took {elapsed:.2f}s"


# ── P6.16 — 50 concurrent "chapter opens" ────────────────────────────────────


class TestConcurrentChapterOpens:
    @pytest.mark.asyncio
    async def test_fifty_concurrent_colorizations_all_succeed(self, tmp_path, monkeypatch):
        _install_fakes(monkeypatch, tmp_path)

        async def _one_open(i: int) -> dict:
            return await colorization_task._run_colorization(
                celery_task_id=f"concurrent-task-{i}",
                anime_id=str(uuid.uuid4()),
                manga_id=f"manga-{i}",
                chapter_id="chapter-uuid",
                chapter="1",
                page="1",
                page_index=0,
                attempt=0,
            )

        started = time.monotonic()
        results = await asyncio.gather(
            *(_one_open(i) for i in range(_CONCURRENT_CHAPTER_OPENS)),
            return_exceptions=True,
        )
        elapsed = time.monotonic() - started

        failures = [r for r in results if isinstance(r, BaseException)]
        assert not failures, f"{len(failures)}/{_CONCURRENT_CHAPTER_OPENS} concurrent opens failed"
        assert all(r["size_bytes"] > 0 for r in results)
        assert elapsed < 10.0, f"{_CONCURRENT_CHAPTER_OPENS} concurrent opens took {elapsed:.2f}s"
