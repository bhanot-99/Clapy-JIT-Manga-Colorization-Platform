"""tests/unit/test_phase5_partial.py

P5.1-P5.4 — Targeted tests for Task Queue, Priority Routing, & Lookahead:
  - Celery app queue/routing config (P5.1).
  - colorize_page: DNA loading, page fetch/decode, pipeline wiring, Redis
    caching, celery_jobs + audit_logs bookkeeping (P5.2).
  - enqueue_lookahead_chapter: per-page fan-out onto the low queue,
    celery_jobs bookkeeping (P5.3).
  - LookaheadEngine: chapter-window planning, bw-mode opt-out, in-flight
    dedup (P5.4).

PRD: F-3.1, F-3.4, F-3.6, F-2.1
Phase: P5.1-P5.4
"""

from __future__ import annotations

import io
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from PIL import Image

from src.celery_app.tasks import colorization as colorization_task
from src.celery_app.tasks import lookahead as lookahead_task
from src.config.celery import celery_app
from src.models.anime_dna import AnimeDNA
from src.models.celery_jobs import CeleryJob
from src.models.reading_status import ReadingStatus
from src.services import cache_manager as cache_manager_module
from src.services.conditioning import ConditioningMerger
from src.services.dna_serializer import DNAMetadata, DominantColor
from src.services.inference_pipeline import InferenceContext, InferencePipeline
from src.services.lookahead_engine import LookaheadEngine, UpcomingChapter
from src.services.mangadex_client import PageFetchResult
from src.services.page_assembly import PageAssembler
from src.services.panel_detection import PanelBoundingBox, PanelDetectionResult
from src.services.screentone_filter import ScreentoneFilterResult
from src.services.text_protection import TextMaskResult
from src.utils.exceptions import ValidationError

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


def _solid_rgb(color: tuple[int, int, int], size: int = 32) -> np.ndarray:
    frame = np.zeros((size, size, 3), dtype=np.uint8)
    frame[:, :] = color
    return frame


def _style_vector(anime_id: str = "bluelock") -> DNAMetadata:
    return DNAMetadata(
        anime_id=anime_id,
        dominant_colors=[
            DominantColor(hex_code="#112233", rgb=(17, 34, 51), cluster_size=100, dominance_rank=1),
        ],
        n_clusters=1,
        requested_clusters=1,
        total_frames=10,
        memory_reduced=False,
        extraction_timestamp="2026-07-22T00:00:00+00:00",
    )


class _FakePanelDetector:
    def __init__(self, panels: list[PanelBoundingBox]) -> None:
        self._panels = panels

    def detect(self, image: Any) -> PanelDetectionResult:
        return PanelDetectionResult(
            panels=self._panels, fallback_used=False, image_shape=image.shape
        )


class _FakeTextProtector:
    def detect_and_mask(self, image: Any) -> TextMaskResult:
        return TextMaskResult(
            mask=np.zeros(image.shape[:2], dtype=np.uint8), regions=[], text_detected=False
        )


class _FakeScreentoneFilter:
    def apply(self, image: Any) -> ScreentoneFilterResult:
        return ScreentoneFilterResult(filtered=image, screentone_detected=False, energy_ratio=0.0)


def _fake_pipeline() -> InferencePipeline:
    """A fully-wired InferencePipeline with cheap fakes for PANEL/TEXT/SCREENTONE
    and a trivial diffusion_fn — no real model download/inference involved."""
    panels = [PanelBoundingBox(panel_index=0, x1=0, y1=0, x2=8, y2=8, confidence=0.9)]

    def diffusion_fn(panel_state: Any, ctx: InferenceContext) -> np.ndarray:
        return _solid_rgb((200, 100, 50), size=8)

    return InferencePipeline(
        panel_detector=_FakePanelDetector(panels),
        text_protector=_FakeTextProtector(),
        screentone_filter=_FakeScreentoneFilter(),
        conditioner=ConditioningMerger(),
        diffusion_fn=diffusion_fn,
        post_process_fn=PageAssembler().assemble,
    )


def _png_bytes(color: tuple[int, int, int] = (10, 20, 30), size: int = 8) -> bytes:
    image = Image.new("RGB", (size, size), color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class _FakeMangaDexClient:
    """Async-context-manager stand-in for MangaDexClient — no real network."""

    last_calls: list[tuple[str, int]] = []

    async def __aenter__(self) -> _FakeMangaDexClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def fetch_page(self, chapter_id: str, page_index: int) -> PageFetchResult:
        _FakeMangaDexClient.last_calls.append((chapter_id, page_index))
        return PageFetchResult(
            chapter_id=chapter_id,
            page_index=page_index,
            content=_png_bytes(),
            content_type="image/png",
            data_saver=False,
        )


# ── P5.1 — Celery app queue/routing config ──────────────────────────────────


class TestCeleryAppConfig:
    def test_high_low_extraction_queues_registered(self) -> None:
        queue_names = {q.name for q in celery_app.conf.task_queues}
        assert {"high", "low", "extraction"} <= queue_names

    def test_colorize_page_routes_to_high_by_default(self) -> None:
        routes = celery_app.conf.task_routes
        assert routes["src.celery_app.tasks.colorization.*"] == {"queue": "high"}

    def test_lookahead_routes_to_low_by_default(self) -> None:
        routes = celery_app.conf.task_routes
        assert routes["src.celery_app.tasks.lookahead.*"] == {"queue": "low"}

    def test_extraction_task_still_routes_to_extraction(self) -> None:
        routes = celery_app.conf.task_routes
        assert routes["src.celery_app.tasks.dna_extraction.*"] == {"queue": "extraction"}


# ── P5.2 — colorize_page ─────────────────────────────────────────────────────


class TestLoadDna:
    @pytest.mark.asyncio
    async def test_loads_valid_style_vector(self, tmp_path, monkeypatch):
        metadata = _style_vector()
        style_path = tmp_path / "style_vector.json"
        style_path.write_text(metadata.model_dump_json())

        record = MagicMock(spec=AnimeDNA)
        record.style_vector_path = str(style_path)
        record.lora_path = "/lora/bluelock.safetensors"
        record.id = uuid.uuid4()

        monkeypatch.setattr(
            colorization_task.DNAPersistence, "get_latest", AsyncMock(return_value=record)
        )

        style_vector, lora_path = await colorization_task._load_dna(MagicMock(), str(uuid.uuid4()))

        assert style_vector.anime_id == "bluelock"
        assert lora_path == "/lora/bluelock.safetensors"

    @pytest.mark.asyncio
    async def test_no_dna_row_raises(self, monkeypatch):
        monkeypatch.setattr(
            colorization_task.DNAPersistence, "get_latest", AsyncMock(return_value=None)
        )

        with pytest.raises(ValidationError):
            await colorization_task._load_dna(MagicMock(), str(uuid.uuid4()))

    @pytest.mark.asyncio
    async def test_missing_style_vector_path_raises(self, monkeypatch):
        record = MagicMock(spec=AnimeDNA)
        record.style_vector_path = None
        record.id = uuid.uuid4()
        monkeypatch.setattr(
            colorization_task.DNAPersistence, "get_latest", AsyncMock(return_value=record)
        )

        with pytest.raises(ValidationError):
            await colorization_task._load_dna(MagicMock(), str(uuid.uuid4()))


class TestFetchPageImage:
    @pytest.mark.asyncio
    async def test_fetches_and_decodes_to_rgb_ndarray(self, monkeypatch):
        _FakeMangaDexClient.last_calls = []
        monkeypatch.setattr(colorization_task, "MangaDexClient", _FakeMangaDexClient)

        image = await colorization_task._fetch_page_image("chapter-1", 3)

        assert isinstance(image, np.ndarray)
        assert image.shape == (8, 8, 3)
        assert image.dtype == np.uint8
        assert _FakeMangaDexClient.last_calls == [("chapter-1", 3)]


class TestBuildPipelineDiffusionAdapter:
    def test_diffusion_fn_unwraps_image_from_diffusion_result(self, monkeypatch):
        fake_result = MagicMock(image=_solid_rgb((1, 2, 3), size=4))
        monkeypatch.setattr(
            colorization_task.DiffusionInference,
            "colorize_panel",
            MagicMock(return_value=fake_result),
        )

        pipeline = colorization_task._build_pipeline()
        panel = PanelBoundingBox(panel_index=0, x1=0, y1=0, x2=4, y2=4, confidence=0.9)
        panel_state = MagicMock(panel=panel, conditioning=MagicMock())
        context = InferenceContext(
            anime_id="a",
            chapter="1",
            page="1",
            page_image=_solid_rgb((0, 0, 0), size=4),
            style_vector=_style_vector(),
        )

        output = pipeline._diffusion_fn(
            panel_state, context
        )  # noqa: SLF001 — testing the adapter closure

        assert np.array_equal(output, fake_result.image)


class TestRunColorizationFullFlow:
    @pytest.mark.asyncio
    async def test_end_to_end_caches_and_records_success(self, tmp_path, monkeypatch):
        metadata = _style_vector()
        style_path = tmp_path / "style_vector.json"
        style_path.write_text(metadata.model_dump_json())

        dna_record = MagicMock(spec=AnimeDNA)
        dna_record.style_vector_path = str(style_path)
        dna_record.lora_path = None
        dna_record.id = uuid.uuid4()

        job = CeleryJob(celery_task_id="task-1", task_name="x", queue="high", started_at=None)

        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
        session.flush = AsyncMock()
        session.refresh = AsyncMock()
        session.commit = AsyncMock()
        session.get = AsyncMock(return_value=job)
        session.add = MagicMock()

        monkeypatch.setattr(
            colorization_task, "get_async_session", lambda: _session_factory(session)
        )
        monkeypatch.setattr(
            colorization_task.DNAPersistence, "get_latest", AsyncMock(return_value=dna_record)
        )
        monkeypatch.setattr(colorization_task, "_build_pipeline", _fake_pipeline)
        _FakeMangaDexClient.last_calls = []
        monkeypatch.setattr(colorization_task, "MangaDexClient", _FakeMangaDexClient)

        fake_redis = MagicMock()
        fake_redis.setex = AsyncMock()
        fake_redis.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_redis)
        )

        result = await colorization_task._run_colorization(
            celery_task_id="task-1",
            anime_id=str(uuid.uuid4()),
            manga_id="manga-1",
            chapter_id="chapter-uuid",
            chapter="5",
            page="1",
            page_index=0,
            attempt=0,
        )

        assert result["cache_key"] == "color:manga-1:5:1"
        assert result["panel_count"] == 1
        assert result["fallback_panels"] == 0
        fake_redis.setex.assert_awaited_once()
        assert job.status == "success"
        assert job.result_json["fallback_panels"] == 0

    @pytest.mark.asyncio
    async def test_started_row_is_committed_before_dna_lookup_can_fail(self, monkeypatch):
        """Regression test (found live, Session 26): a real DB + a real anime
        with no DNA yet showed the "started" celery_jobs row silently
        vanishing on a DNA-lookup failure — it was inserted in the same
        uncommitted transaction as the (failing) DNA lookup, so the whole
        thing rolled back, and `_record_attempt_failure` then found no row
        to update either. `_upsert_job_started`'s commit must happen in its
        own transaction, before `_load_dna` gets a chance to fail — mirrors
        `dna_extraction.py::_run_extraction`'s already-correct P3.8 pattern.
        """
        job = CeleryJob(celery_task_id="task-3", task_name="x", queue="high", started_at=None)

        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
        session.flush = AsyncMock()
        session.refresh = AsyncMock(side_effect=lambda obj: None)
        session.commit = AsyncMock()
        session.get = AsyncMock(return_value=job)
        session.add = MagicMock()

        monkeypatch.setattr(
            colorization_task, "get_async_session", lambda: _session_factory(session)
        )
        monkeypatch.setattr(
            colorization_task.DNAPersistence, "get_latest", AsyncMock(return_value=None)
        )

        with pytest.raises(ValidationError):
            await colorization_task._run_colorization(
                celery_task_id="task-3",
                anime_id=str(uuid.uuid4()),
                manga_id="manga-1",
                chapter_id="chapter-uuid",
                chapter="5",
                page="1",
                page_index=0,
                attempt=0,
            )

        added_jobs = [
            call.args[0]
            for call in session.add.call_args_list
            if isinstance(call.args[0], CeleryJob)
        ]
        assert added_jobs and added_jobs[0].status == "started"
        # The regression: in the old single-transaction structure, commit()
        # sat on the line *after* the failing DNA lookup and was never
        # reached — this assertion is what actually catches a revert.
        session.commit.assert_awaited()

    @pytest.mark.asyncio
    async def test_final_failure_writes_audit_log(self, monkeypatch):
        job = CeleryJob(celery_task_id="task-2", task_name="x", queue="high")
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: job))
        session.commit = AsyncMock()
        session.add = MagicMock()
        monkeypatch.setattr(
            colorization_task, "get_async_session", lambda: _session_factory(session)
        )

        await colorization_task._record_attempt_failure(
            celery_task_id="task-2",
            anime_id="anime-1",
            manga_id="manga-1",
            chapter="5",
            page="1",
            exc=RuntimeError("boom"),
            is_final=True,
        )

        assert job.status == "failed"
        added = [call.args[0] for call in session.add.call_args_list]
        assert any(getattr(row, "event_type", None) == "inference.failed" for row in added)

    @pytest.mark.asyncio
    async def test_non_final_failure_writes_no_audit_log(self, monkeypatch):
        job = CeleryJob(celery_task_id="task-3", task_name="x", queue="high")
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: job))
        session.commit = AsyncMock()
        session.add = MagicMock()
        monkeypatch.setattr(
            colorization_task, "get_async_session", lambda: _session_factory(session)
        )

        await colorization_task._record_attempt_failure(
            celery_task_id="task-3",
            anime_id="anime-1",
            manga_id="manga-1",
            chapter="5",
            page="1",
            exc=RuntimeError("boom"),
            is_final=False,
        )

        assert job.status == "started"
        session.add.assert_not_called()


# ── P5.3 — enqueue_lookahead_chapter ─────────────────────────────────────────


class TestEnqueueLookaheadChapter:
    @pytest.mark.asyncio
    async def test_dispatches_one_colorize_page_per_page_on_low_queue(self, monkeypatch):
        job = CeleryJob(celery_task_id="lh-1", task_name="x", queue="low")
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
        session.flush = AsyncMock()
        session.refresh = AsyncMock()
        session.commit = AsyncMock()
        session.get = AsyncMock(return_value=job)

        monkeypatch.setattr(lookahead_task, "get_async_session", lambda: _session_factory(session))
        mock_apply_async = MagicMock()
        monkeypatch.setattr(lookahead_task.colorize_page, "apply_async", mock_apply_async)

        result = await lookahead_task._run_enqueue(
            celery_task_id="lh-1",
            anime_id="anime-1",
            manga_id="manga-1",
            chapter_id="chapter-6",
            chapter="6",
            page_count=3,
            attempt=0,
        )

        assert result["dispatched_pages"] == ["1", "2", "3"]
        assert mock_apply_async.call_count == 3
        for call in mock_apply_async.call_args_list:
            assert call.kwargs["queue"] == "low"
            assert call.kwargs["kwargs"]["chapter_id"] == "chapter-6"
        assert job.status == "success"
        assert job.result_json["dispatched_pages"] == ["1", "2", "3"]


# ── P5.4 — LookaheadEngine ───────────────────────────────────────────────────


def _reading_status(mode: str = "auto") -> ReadingStatus:
    return ReadingStatus(
        user_id="user-1",
        manga_id="manga-1",
        current_chapter="5",
        current_page=1,
        colorization_mode=mode,
    )


class TestLookaheadEngineBuildPlan:
    def test_selects_next_n_ascending_after_current(self):
        engine = LookaheadEngine(chapter_count=2)
        available = [
            UpcomingChapter("id-10", 10, 5),
            UpcomingChapter("id-6", 6, 10),
            UpcomingChapter("id-7", 7, 8),
            UpcomingChapter("id-3", 3, 9),
        ]

        plan = engine.build_plan(current_chapter_num=5, available_chapters=available)

        assert [ch.chapter_num for ch in plan] == [6, 7]


class TestLookaheadEngineTrigger:
    @pytest.mark.asyncio
    async def test_bw_mode_skips_entirely(self, monkeypatch):
        engine = LookaheadEngine(chapter_count=5)
        session = MagicMock()
        session.execute = AsyncMock()
        mock_delay = MagicMock()
        monkeypatch.setattr(
            "src.services.lookahead_engine.enqueue_lookahead_chapter.delay", mock_delay
        )

        result = await engine.trigger(
            session,
            anime_id="anime-1",
            manga_id="manga-1",
            reading_status=_reading_status(mode="bw"),
            current_chapter_num=5,
            available_chapters=[UpcomingChapter("id-6", 6, 10)],
        )

        assert result.skipped_bw_mode is True
        assert result.dispatched == []
        session.execute.assert_not_called()
        mock_delay.assert_not_called()

    @pytest.mark.asyncio
    async def test_dedups_already_in_flight_chapters(self, monkeypatch):
        engine = LookaheadEngine(chapter_count=5)
        session = MagicMock()
        # Chapter 6 already in flight, chapter 7 is not.
        session.execute = AsyncMock(
            side_effect=[
                MagicMock(scalar_one_or_none=lambda: uuid.uuid4()),
                MagicMock(scalar_one_or_none=lambda: None),
            ]
        )
        mock_delay = MagicMock()
        monkeypatch.setattr(
            "src.services.lookahead_engine.enqueue_lookahead_chapter.delay", mock_delay
        )

        result = await engine.trigger(
            session,
            anime_id="anime-1",
            manga_id="manga-1",
            reading_status=_reading_status(),
            current_chapter_num=5,
            available_chapters=[UpcomingChapter("id-6", 6, 10), UpcomingChapter("id-7", 7, 8)],
        )

        assert result.dispatched == [7]
        assert result.skipped_in_flight == [6]
        mock_delay.assert_called_once_with(
            anime_id="anime-1", manga_id="manga-1", chapter_id="id-7", chapter="7", page_count=8
        )

    @pytest.mark.asyncio
    async def test_already_in_flight_query_is_capped_to_one_row(self):
        """Regression test — Phase 10 P10.2 load test found this raising
        MultipleResultsFound under concurrent readers: two racing requests
        can each insert their own celery_jobs row for the same
        (anime_id, chapter) before either settles, since there's no DB-level
        dedup on that combination. This is an existence check, not a
        uniqueness constraint, so the query must cap itself to 1 row rather
        than trusting the data to never have duplicates.
        """
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: uuid.uuid4()))

        await LookaheadEngine._already_in_flight(session, anime_id="anime-1", chapter_num=6)

        executed_stmt = session.execute.call_args[0][0]
        assert "LIMIT" in str(executed_stmt).upper()
