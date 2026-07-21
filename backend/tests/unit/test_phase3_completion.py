"""tests/unit/test_phase3_completion.py

P3.11 — Targeted tests for the Offline DNA Clustering Engine:
  - Centroid validation (shape, NaN/Inf, bounds).
  - Clustering convergence (ColorPaletteClustering + DNAExtractor end-to-end).
  - DNA serialization JSON schema (DNASerializer / DNAMetadata).
  - DB persistence (DNAPersistence, mocked AsyncSession).
  - Daily extraction dispatch cron (beat_schedule + dispatch_daily_dna_extractions).
  - Audit logging on extraction success/failure (rules.md A2).

PRD: F-1.8, F-1.9, F-1.11, F-1.12, F-1.5
Phase: P3.11
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from sqlalchemy import Update

from src.celery_app import beat_schedule
from src.celery_app.tasks import dna_extraction as dna_extraction_task
from src.config.settings import get_settings
from src.models.anime_dna import AnimeDNA
from src.models.anime_metadata import AnimeMetadata
from src.models.audit_logs import AuditLog
from src.models.celery_jobs import CeleryJob
from src.services.batch_collector import BatchCollector
from src.services.centroid_validator import validate_centroids
from src.services.color_clustering import ColorPaletteClustering
from src.services.dna_extractor import DNAExtractionResult, DNAExtractor
from src.services.dna_persistence import DNAPersistence
from src.services.dna_serializer import DNAMetadata, DNASerializer
from src.utils.exceptions import DNAExtractionError, ValidationError

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def settings_override(monkeypatch):
    """Temporarily override settings via env vars, clearing the LRU cache.

    Returns a callable ``apply(**overrides)`` that sets env vars (upper-cased
    field names) and returns a freshly-built ``Settings`` instance. Restores
    the cache on teardown so later tests see the real environment again.
    """

    def _apply(**overrides: object) -> object:
        for key, value in overrides.items():
            monkeypatch.setenv(key.upper(), str(value))
        get_settings.cache_clear()
        return get_settings()

    yield _apply
    get_settings.cache_clear()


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


def _solid_bgr_frame(bgr: tuple[int, int, int], size: int = 8) -> np.ndarray:
    """Build a small solid-color uint8 BGR frame for pipeline tests."""
    frame = np.zeros((size, size, 3), dtype=np.uint8)
    frame[:, :] = bgr
    return frame


# ── Centroid validation ───────────────────────────────────────────────────────


class TestCentroidValidator:
    """P3.5 — validate_centroids bounds/shape/NaN checks."""

    def test_valid_centroids_pass(self):
        centroids = np.array([[0, 0, 0], [255, 255, 255], [128, 64, 32]], dtype=np.uint8)
        validate_centroids(centroids, expected_clusters=3)  # should not raise

    def test_none_rejected(self):
        with pytest.raises(ValidationError, match="is None"):
            validate_centroids(None, expected_clusters=3)

    def test_wrong_type_rejected(self):
        with pytest.raises(ValidationError, match="numpy ndarray"):
            validate_centroids([[0, 0, 0]], expected_clusters=1)

    def test_wrong_shape_rejected(self):
        centroids = np.zeros((3, 4), dtype=np.float64)
        with pytest.raises(ValidationError, match="shape"):
            validate_centroids(centroids, expected_clusters=3)

    def test_wrong_row_count_rejected(self):
        centroids = np.zeros((2, 3), dtype=np.float64)
        with pytest.raises(ValidationError, match="expected_clusters"):
            validate_centroids(centroids, expected_clusters=5)

    def test_nan_rejected(self):
        centroids = np.array([[0.0, 0.0, 0.0], [np.nan, 1.0, 1.0]])
        with pytest.raises(ValidationError, match="NaN or Inf"):
            validate_centroids(centroids, expected_clusters=2)

    def test_inf_rejected(self):
        centroids = np.array([[0.0, 0.0, 0.0], [np.inf, 1.0, 1.0]])
        with pytest.raises(ValidationError, match="NaN or Inf"):
            validate_centroids(centroids, expected_clusters=2)

    def test_out_of_bounds_rejected(self):
        centroids = np.array([[0.0, 0.0, 0.0], [300.0, 1.0, 1.0]])
        with pytest.raises(ValidationError, match=r"\[0.0, 255.0\]"):
            validate_centroids(centroids, expected_clusters=2)


# ── Clustering convergence ────────────────────────────────────────────────────


class TestColorPaletteClusteringConvergence:
    """P3.1 — ColorPaletteClustering converges to the true cluster centers."""

    def test_converges_to_known_centers(self):
        # fit_batch expects [0, 1]-normalised float32 RGB (get_centroids()
        # denormalises by *255 on the way out) — see ColorPaletteClustering's
        # class docstring.
        rng = np.random.default_rng(seed=42)
        centers_255 = np.array([[10.0, 10.0, 10.0], [200.0, 50.0, 50.0], [50.0, 200.0, 50.0]])
        centers_unit = centers_255 / 255.0
        clustering = ColorPaletteClustering(n_clusters=3, random_state=42)

        for _ in range(20):
            batch = np.vstack(
                [c + rng.normal(scale=0.004, size=(50, 3)) for c in centers_unit]
            ).astype(np.float32)
            clustering.fit_batch(np.clip(batch, 0.0, 1.0))

        found_centroids = clustering.get_centroids().astype(np.float64)
        expected_centroids = np.clip(centers_255, 0, 255)

        # Every true center must have a fitted centroid within tolerance
        # (order is not guaranteed to match `centers`).
        for expected in expected_centroids:
            closest_distance = np.min(np.linalg.norm(found_centroids - expected, axis=1))
            assert (
                closest_distance < 15.0
            ), f"No fitted centroid converged near {expected}; got {found_centroids}"

    def test_get_cluster_sizes_sums_to_last_batch(self):
        clustering = ColorPaletteClustering(n_clusters=2, random_state=1)
        batch = np.array([[0.0, 0.0, 0.0]] * 30 + [[1.0, 1.0, 1.0]] * 30, dtype=np.float32)
        clustering.fit_batch(batch)

        sizes = clustering.get_cluster_sizes()
        assert sum(sizes.values()) == 60

    def test_reduce_clusters_restarts_fit_state(self):
        clustering = ColorPaletteClustering(n_clusters=4, random_state=1)
        clustering.fit_batch(np.random.default_rng(0).random((40, 3)).astype(np.float32) * 255)
        assert clustering.is_fitted

        clustering.reduce_clusters(2)
        assert clustering.n_clusters == 2
        assert not clustering.is_fitted
        assert clustering.sample_count == 0

    def test_not_fitted_raises(self):
        from src.utils.exceptions import ServiceError

        clustering = ColorPaletteClustering(n_clusters=2)
        with pytest.raises(ServiceError):
            clustering.get_centroids()


class TestDNAExtractorPipeline:
    """P3.2 — DNAExtractor end-to-end: raw BGR frames -> converged palette."""

    def test_extracts_known_solid_colors(self):
        # Each batch mixes all three colors — MiniBatchKMeans.partial_fit only
        # nudges existing centroids toward the batch it's given (it never
        # re-clusters from scratch), so a batch containing only a subset of
        # colors can strand a centroid between them. Interleaving all colors
        # in every batch is what lets a streaming fit actually converge.
        red, green, blue = (0, 0, 255), (0, 255, 0), (255, 0, 0)  # BGR
        colors = [red, green, blue]
        batches = [[(i, _solid_bgr_frame(c)) for i, c in enumerate(colors)] for _ in range(4)]

        extractor = DNAExtractor(anime_id="test-anime", n_clusters=3, min_clusters=1)
        result = extractor.extract(iter(batches))

        assert isinstance(result, DNAExtractionResult)
        assert result.n_clusters == 3
        assert result.total_frames == 12
        assert result.memory_reduced is False
        assert len(result.dominant_colors_hex) == 3

        # Solid-color frames resize losslessly, so centroids should land
        # exactly on the known RGB values (channel order flips BGR -> RGB).
        expected_hex = {"#ff0000", "#00ff00", "#0000ff"}
        assert set(result.dominant_colors_hex) == expected_hex

    def test_empty_batches_raises(self):
        extractor = DNAExtractor(anime_id="test-anime", n_clusters=2, min_clusters=1)
        with pytest.raises(DNAExtractionError, match="No frames were clustered"):
            extractor.extract(iter([]))

    def test_invalid_cluster_config_rejected(self):
        with pytest.raises(ValidationError, match="min_clusters"):
            DNAExtractor(anime_id="x", n_clusters=2, min_clusters=4)


# ── JSON schema (DNASerializer / DNAMetadata) ─────────────────────────────────


class TestDNASerializerSchema:
    """P3.3 — DNAExtractionResult -> validated, schema-correct DNAMetadata."""

    @staticmethod
    def _make_result(**overrides: object) -> DNAExtractionResult:
        defaults: dict[str, object] = {
            "anime_id": "test-anime",
            "n_clusters": 3,
            "requested_clusters": 3,
            "total_frames": 10,
            "dominant_colors_hex": ["#ff0000", "#00ff00", "#0000ff"],
            "cluster_sizes": {0: 5, 1: 20, 2: 10},
            "memory_reduced": False,
            "peak_memory_mb": 100.0,
            "duration_seconds": 1.5,
        }
        defaults.update(overrides)
        return DNAExtractionResult(**defaults)  # type: ignore[arg-type]

    def test_serialize_produces_valid_schema(self):
        metadata = DNASerializer.serialize(self._make_result())

        assert isinstance(metadata, DNAMetadata)
        assert metadata.anime_id == "test-anime"
        assert metadata.n_clusters == 3
        assert len(metadata.dominant_colors) == 3
        for color in metadata.dominant_colors:
            assert color.hex_code.startswith("#")
            assert len(color.hex_code) == 7
            assert all(0 <= c <= 255 for c in color.rgb)

    def test_dominant_colors_ranked_by_cluster_size_descending(self):
        metadata = DNASerializer.serialize(self._make_result())

        ranks = [c.dominance_rank for c in metadata.dominant_colors]
        assert ranks == sorted(ranks)  # 1, 2, 3 ... in order
        sizes_in_rank_order = [c.cluster_size for c in metadata.dominant_colors]
        assert sizes_in_rank_order == sorted(sizes_in_rank_order, reverse=True)
        # cluster index 1 (size 20) is the largest -> rank 1
        assert metadata.dominant_colors[0].hex_code == "#00ff00"

    def test_empty_dominant_colors_rejected(self):
        with pytest.raises(ValidationError, match="serialization failed"):
            DNASerializer.serialize(self._make_result(dominant_colors_hex=[], cluster_sizes={}))

    def test_json_round_trip(self, tmp_path):
        metadata = DNASerializer.serialize(self._make_result())

        json_str = DNASerializer.to_json(metadata)
        assert '"anime_id"' in json_str
        assert '"dominant_colors"' in json_str

        output_path = DNASerializer.write_to_file(metadata, str(tmp_path / "style_vector.json"))
        written = DNAMetadata.model_validate_json(open(output_path, encoding="utf-8").read())
        assert written == metadata


# ── DB persistence (DNAPersistence, mocked AsyncSession) ──────────────────────


class TestDNAPersistence:
    """P3.4 — DNAPersistence.save() version increment + field mapping."""

    @staticmethod
    def _make_metadata(**overrides: object) -> DNAMetadata:
        result = TestDNASerializerSchema._make_result(**overrides)
        return DNASerializer.serialize(result)

    @pytest.mark.asyncio
    async def test_first_extraction_gets_version_1(self):
        session = MagicMock()
        session.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
        )
        session.flush = AsyncMock()
        session.refresh = AsyncMock()

        metadata = self._make_metadata()
        record = await DNAPersistence.save(
            db=session,
            anime_id=uuid.uuid4(),
            metadata=metadata,
            style_vector_path="/tmp/style_vector.json",
        )

        assert record.version == 1
        assert record.frame_count == metadata.total_frames
        assert record.cluster_count == metadata.n_clusters
        assert record.style_vector_path == "/tmp/style_vector.json"
        session.add.assert_called_once()

    @pytest.mark.asyncio
    async def test_reextraction_increments_version(self):
        existing = AnimeDNA(version=2)
        session = MagicMock()
        session.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=existing))
        )
        session.flush = AsyncMock()
        session.refresh = AsyncMock()

        record = await DNAPersistence.save(
            db=session, anime_id=uuid.uuid4(), metadata=self._make_metadata()
        )

        assert record.version == 3

    @pytest.mark.asyncio
    async def test_persistence_failure_wraps_in_database_error(self):
        from src.utils.exceptions import DatabaseError

        session = MagicMock()
        session.execute = AsyncMock(side_effect=RuntimeError("connection lost"))

        with pytest.raises(DatabaseError):
            await DNAPersistence.save(
                db=session, anime_id=uuid.uuid4(), metadata=self._make_metadata()
            )

    def test_quality_score_reflects_cluster_retention(self):
        full = self._make_metadata(n_clusters=8, requested_clusters=8)
        reduced = self._make_metadata(
            n_clusters=3,
            requested_clusters=8,
            dominant_colors_hex=["#ff0000", "#00ff00", "#0000ff"],
            cluster_sizes={0: 1, 1: 1, 2: 1},
        )

        assert DNAPersistence._quality_score(full) == 1.0
        assert DNAPersistence._quality_score(reduced) == pytest.approx(3 / 8)


# ── Daily extraction dispatch cron (P3.9) ─────────────────────────────────────


class TestBeatSchedule:
    """P3.9 — build_beat_schedule respects the enable_dna_extraction_cron flag."""

    def test_schedule_present_when_enabled(self, settings_override):
        settings_override(enable_dna_extraction_cron=True)
        schedule = beat_schedule.build_beat_schedule()
        assert beat_schedule.DAILY_DNA_EXTRACTION_ENTRY in schedule
        entry = schedule[beat_schedule.DAILY_DNA_EXTRACTION_ENTRY]
        assert entry["task"] == (
            "src.celery_app.tasks.dna_extraction.dispatch_daily_dna_extractions"
        )
        assert entry["options"] == {"queue": "extraction"}

    def test_schedule_empty_when_disabled(self, settings_override):
        settings_override(enable_dna_extraction_cron=False)
        assert beat_schedule.build_beat_schedule() == {}


class TestDispatchDailyDnaExtractions:
    """P3.9 — dispatch_daily_dna_extractions queues ready anime, skips others."""

    @pytest.mark.asyncio
    async def test_dispatches_ready_and_skips_missing_manifest(
        self, monkeypatch, tmp_path, settings_override
    ):
        settings_override(dna_manifest_dir=str(tmp_path), dna_extraction_daily_quota=5)

        ready_id = uuid.uuid4()
        pending_id = uuid.uuid4()
        (tmp_path / str(ready_id)).mkdir()
        (tmp_path / str(ready_id) / "manifest.json").write_text("{}")
        # pending_id intentionally has no manifest directory.

        ready_anime = MagicMock(spec=AnimeMetadata)
        ready_anime.id = ready_id
        pending_anime = MagicMock(spec=AnimeMetadata)
        pending_anime.id = pending_id

        session = MagicMock()
        session.execute = AsyncMock(
            return_value=MagicMock(
                scalars=MagicMock(
                    return_value=MagicMock(all=MagicMock(return_value=[ready_anime, pending_anime]))
                )
            )
        )
        monkeypatch.setattr(
            dna_extraction_task, "get_async_session", lambda: _session_factory(session)
        )
        mock_delay = MagicMock()
        monkeypatch.setattr(dna_extraction_task.extract_dna_batch, "delay", mock_delay)

        result = await dna_extraction_task._dispatch_pending_extractions()

        assert result["dispatched"] == [str(ready_id)]
        assert result["skipped"] == [str(pending_id)]
        mock_delay.assert_called_once_with(
            anime_id=str(ready_id),
            manifest_path=str(tmp_path / str(ready_id) / "manifest.json"),
        )


# ── Audit logging on extraction (P3.10) ───────────────────────────────────────


class TestAuditLogOnExtraction:
    """P3.10 — extraction success and terminal failure both write audit_logs."""

    @pytest.mark.asyncio
    async def test_final_failure_writes_audit_log(self, monkeypatch):
        job = CeleryJob(celery_task_id="task-123", task_name="x", queue="extraction")
        session = MagicMock()
        session.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=job))
        )
        session.commit = AsyncMock()
        monkeypatch.setattr(
            dna_extraction_task, "get_async_session", lambda: _session_factory(session)
        )

        await dna_extraction_task._record_attempt_failure(
            celery_task_id="task-123",
            anime_id="anime-42",
            exc=RuntimeError("boom"),
            is_final=True,
        )

        assert job.status == "failed"
        added = [call.args[0] for call in session.add.call_args_list]
        audit_rows = [row for row in added if isinstance(row, AuditLog)]
        assert len(audit_rows) == 1
        assert audit_rows[0].event_type == "dna.extraction_failed"
        assert audit_rows[0].entity_id == "anime-42"

    @pytest.mark.asyncio
    async def test_non_final_failure_writes_no_audit_log(self, monkeypatch):
        job = CeleryJob(celery_task_id="task-123", task_name="x", queue="extraction")
        session = MagicMock()
        session.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=job))
        )
        session.commit = AsyncMock()
        monkeypatch.setattr(
            dna_extraction_task, "get_async_session", lambda: _session_factory(session)
        )

        await dna_extraction_task._record_attempt_failure(
            celery_task_id="task-123",
            anime_id="anime-42",
            exc=RuntimeError("boom"),
            is_final=False,
        )

        assert job.status == "started"
        session.add.assert_not_called()


class TestRunExtractionMarksDnaReady:
    """P3.9 regression — a successful extraction must flip anime_metadata.dna_ready.

    Caught by running the real (non-mocked) pipeline against a live Postgres
    instance: dispatch_daily_dna_extractions selects on dna_ready=False, so
    without this update an already-completed anime would be re-dispatched
    by the daily cron forever instead of ever being excluded.
    """

    @pytest.mark.asyncio
    async def test_success_sets_dna_ready_true(self, tmp_path, monkeypatch):
        anime_id = str(uuid.uuid4())
        colors = [(0, 0, 255), (0, 255, 0), (255, 0, 0)]
        collector = BatchCollector(str(tmp_path / "manifest"), batch_size=3)
        idx = 0
        for _ in range(2):
            for color in colors:
                collector.add(idx, _solid_bgr_frame(color))
                idx += 1
        summary = collector.finalise()

        session = MagicMock()
        session.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
        )
        session.get = AsyncMock(
            return_value=CeleryJob(celery_task_id="t-1", task_name="x", queue="extraction")
        )
        session.flush = AsyncMock()
        session.refresh = AsyncMock()
        session.commit = AsyncMock()
        monkeypatch.setattr(
            dna_extraction_task, "get_async_session", lambda: _session_factory(session)
        )

        await dna_extraction_task._run_extraction(
            celery_task_id="t-1",
            anime_id=anime_id,
            manifest_path=summary.manifest_path,
            n_clusters=4,
            style_vector_dir=None,
            attempt=0,
        )

        executed_statements = [call.args[0] for call in session.execute.call_args_list if call.args]
        dna_ready_updates = [stmt for stmt in executed_statements if isinstance(stmt, Update)]
        assert len(dna_ready_updates) == 1
