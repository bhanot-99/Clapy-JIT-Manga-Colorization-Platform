"""tests/unit/test_phase2_completion.py

P2.11 — Targeted tests for:
  - Frame count accuracy (extracted vs. expected for a given stride).
  - Stride calculation correctness across multiple FPS scenarios.
  - Batch collector cleanup (directory removed cleanly).
  - Graceful shutdown (ShutdownAwareIterator, safe_close, CloseMixin).
  - StreamMetadataLogger (log emission, sidecar file, from_extraction_stats).

PRD: F-1.6, F-1.7
Phase: P2.11
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
import pytest

# ─────────────────────────────────────────────────────────────────────────────
# P2.11-A: Stride calculation tests
# ─────────────────────────────────────────────────────────────────────────────


class TestStrideCalculation:
    """Verify FrameSamplingCalculator stride maths across FPS scenarios."""

    @pytest.mark.parametrize(
        "source_fps, target_fps, expected_stride",
        [
            (24.0, 1, 24),
            (30.0, 1, 30),
            (30.0, 2, 15),
            (60.0, 1, 60),
            (60.0, 4, 15),
            (24.0, 12, 2),
            (25.0, 5, 5),
        ],
    )
    def test_stride_parametrised(self, source_fps, target_fps, expected_stride):
        """stride == floor(source_fps / target_fps) for various inputs."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=source_fps, source_total_frames=1000)
        plan = calc.compute(target_fps=target_fps)
        assert plan.stride == expected_stride, (
            f"source_fps={source_fps}, target_fps={target_fps}: "
            f"expected stride {expected_stride}, got {plan.stride}"
        )

    def test_stride_one_when_target_exceeds_source(self):
        """Stride is 1 (emit every frame) when target_fps > source_fps."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=10.0, source_total_frames=100)
        plan = calc.compute(target_fps=60)
        assert plan.stride == 1

    def test_estimated_frames_matches_formula(self):
        """estimated_frames == ceil(total_frames / stride)."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=24.0, source_total_frames=1000)
        plan = calc.compute(target_fps=1)
        assert plan.estimated_frames == math.ceil(1000 / plan.stride)

    def test_estimated_batches_correct(self):
        """estimated_batches == ceil(estimated_frames / batch_size)."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=24.0, source_total_frames=480, batch_size=10)
        plan = calc.compute(target_fps=1)
        assert plan.estimated_batches == math.ceil(plan.estimated_frames / 10)

    def test_duration_seconds(self):
        """source_duration_s == total_frames / source_fps."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=24.0, source_total_frames=240)
        plan = calc.compute(target_fps=1)
        assert plan.source_duration_s == pytest.approx(10.0, abs=0.01)

    def test_invalid_source_fps_raises(self):
        """ValidationError when source_fps <= 0."""
        from src.services.frame_sampler import FrameSamplingCalculator
        from src.utils.exceptions import ValidationError

        with pytest.raises(ValidationError, match="source_fps"):
            FrameSamplingCalculator(source_fps=0.0, source_total_frames=100)

    def test_invalid_total_frames_raises(self):
        """ValidationError when source_total_frames < 1."""
        from src.services.frame_sampler import FrameSamplingCalculator
        from src.utils.exceptions import ValidationError

        with pytest.raises(ValidationError, match="source_total_frames"):
            FrameSamplingCalculator(source_fps=24.0, source_total_frames=0)

    def test_invalid_target_fps_raises(self):
        """ValidationError when target_fps < 1."""
        from src.services.frame_sampler import FrameSamplingCalculator
        from src.utils.exceptions import ValidationError

        calc = FrameSamplingCalculator(source_fps=24.0, source_total_frames=240)
        with pytest.raises(ValidationError, match="target_fps"):
            calc.compute(target_fps=0)

    def test_from_metadata_factory(self):
        """from_metadata() builds a correct calculator from a metadata dict."""
        from src.services.frame_sampler import FrameSamplingCalculator

        meta = {"fps": 30.0, "total_frames": 600}
        calc = FrameSamplingCalculator.from_metadata(meta, batch_size=20)
        assert calc.source_fps == 30.0
        assert calc.source_total_frames == 600
        assert calc.batch_size == 20

    def test_from_metadata_missing_key_raises(self):
        """from_metadata() raises ValidationError when keys are missing."""
        from src.services.frame_sampler import FrameSamplingCalculator
        from src.utils.exceptions import ValidationError

        with pytest.raises(ValidationError, match="missing required key"):
            FrameSamplingCalculator.from_metadata({"fps": 24.0})  # missing total_frames

    def test_plan_summary_string(self):
        """SamplingPlan.summary() returns a non-empty descriptive string."""
        from src.services.frame_sampler import FrameSamplingCalculator

        plan = FrameSamplingCalculator(source_fps=24.0, source_total_frames=240).compute(1)
        summary = plan.summary()
        assert "stride=24" in summary
        assert "24.0fps" in summary


# ─────────────────────────────────────────────────────────────────────────────
# P2.11-B: Frame count accuracy
# ─────────────────────────────────────────────────────────────────────────────


class TestFrameCountAccuracy:
    """Verify that BatchCollector tracks frame counts correctly."""

    def test_exact_multiples(self, tmp_path):
        """100 frames into batch_size=10 produces exactly 10 batches."""
        from src.services.batch_collector import BatchCollector

        frames = ((i, np.zeros((8, 8, 3), dtype=np.uint8)) for i in range(100))
        out = tmp_path / "exact"
        collector = BatchCollector(str(out), batch_size=10)
        list(collector.collect(frames))
        summary = collector.finalise()

        assert summary.total_frames == 100
        assert summary.total_batches == 10

    def test_partial_last_batch(self, tmp_path):
        """103 frames into batch_size=10 → 10 full + 1 partial = 11 batches."""
        from src.services.batch_collector import BatchCollector

        frames = ((i, np.zeros((8, 8, 3), dtype=np.uint8)) for i in range(103))
        out = tmp_path / "partial"
        collector = BatchCollector(str(out), batch_size=10)
        list(collector.collect(frames))
        summary = collector.finalise()

        assert summary.total_frames == 103
        assert summary.total_batches == 11

    def test_zero_frames_no_batches(self, tmp_path):
        """Zero frames produces zero batch files but finalise() still works."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "zero"
        collector = BatchCollector(str(out), batch_size=10)
        list(collector.collect(iter([])))
        summary = collector.finalise()

        assert summary.total_frames == 0
        assert summary.total_batches == 0

    def test_single_frame_one_batch(self, tmp_path):
        """One frame produces exactly one batch file."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "single"
        collector = BatchCollector(str(out), batch_size=10)
        list(collector.collect(iter([(0, np.zeros((4, 4, 3), dtype=np.uint8))])))
        summary = collector.finalise()

        assert summary.total_frames == 1
        assert summary.total_batches == 1

    def test_total_frames_property_includes_buffer(self, tmp_path):
        """total_frames_collected includes frames still buffered."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "buf"
        collector = BatchCollector(str(out), batch_size=10)
        # Add 7 frames — buffer not yet flushed
        for i in range(7):
            collector.add(i, np.zeros((4, 4, 3), dtype=np.uint8))
        # total_frames_collected should reflect 7
        assert collector.total_frames_collected == 7
        collector.finalise()
        # After finalise, the buffer is flushed
        assert collector.total_frames_collected == 7


# ─────────────────────────────────────────────────────────────────────────────
# P2.11-C: Cleanup tests
# ─────────────────────────────────────────────────────────────────────────────


class TestCleanup:
    """Verify BatchCollector cleanup is thorough and idempotent."""

    def test_cleanup_removes_all_files(self, tmp_path):
        """cleanup() removes the entire output directory and all contents."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "cleanup_test"
        collector = BatchCollector(str(out), batch_size=5)
        frames = ((i, np.zeros((4, 4, 3), dtype=np.uint8)) for i in range(12))
        list(collector.collect(frames))
        collector.finalise()

        assert out.exists()
        assert any(out.glob("batch_*.pkl.gz"))

        collector.cleanup()

        assert not out.exists()

    def test_cleanup_idempotent(self, tmp_path):
        """cleanup() is safe to call multiple times."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "idem"
        collector = BatchCollector(str(out), batch_size=3)
        list(collector.collect(iter([(0, np.zeros((4, 4, 3), dtype=np.uint8))])))
        collector.finalise()
        collector.cleanup()
        # Second call must not raise
        collector.cleanup()

    def test_cleanup_nonexistent_dir_safe(self, tmp_path):
        """cleanup() on a directory that never existed does not raise."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "never_existed"
        collector = BatchCollector.__new__(BatchCollector)
        collector._output_dir = out
        collector._batch_size = 10
        collector._source_fps = 0.0
        collector._buffer = []
        collector._batch_index = 0
        collector._manifests = []
        collector._total_frames = 0
        collector._total_size_bytes = 0
        collector._errors = []
        collector._start_time = time.monotonic()
        collector._finalised = False
        collector.cleanup()  # must not raise


# ─────────────────────────────────────────────────────────────────────────────
# P2.11-D: Graceful shutdown tests
# ─────────────────────────────────────────────────────────────────────────────


class TestGracefulShutdown:
    """Verify ShutdownAwareIterator, safe_close, and CloseMixin."""

    def setup_method(self):
        """Reset shutdown flag before each test."""
        from src.services.graceful_shutdown import reset_shutdown_flag
        reset_shutdown_flag()

    def test_shutdown_aware_iterator_passes_through(self):
        """ShutdownAwareIterator yields all items when no shutdown signal."""
        from src.services.graceful_shutdown import ShutdownAwareIterator

        data = list(range(10))
        result = list(ShutdownAwareIterator(iter(data)))
        assert result == data

    def test_shutdown_aware_iterator_stops_on_signal(self):
        """ShutdownAwareIterator stops mid-iteration when flag is set."""
        from src.services.graceful_shutdown import (
            ShutdownAwareIterator,
            _shutdown_event,
        )

        collected = []
        _shutdown_event.set()  # pre-set the flag

        for item in ShutdownAwareIterator(iter(range(100))):
            collected.append(item)  # pragma: no branch

        # Should have stopped immediately — nothing collected
        assert collected == []

    def test_shutdown_aware_iterator_calls_on_stop(self):
        """on_stop callback is invoked when shutdown interrupts iteration."""
        from src.services.graceful_shutdown import (
            ShutdownAwareIterator,
            _shutdown_event,
        )

        called = []
        _shutdown_event.set()

        def _on_stop():
            called.append(True)

        list(ShutdownAwareIterator(iter(range(10)), on_stop=_on_stop))
        assert called == [True]

    def test_shutdown_aware_iterator_on_stop_error_suppressed(self):
        """Exception in on_stop callback is suppressed (logged, not re-raised)."""
        from src.services.graceful_shutdown import (
            ShutdownAwareIterator,
            _shutdown_event,
        )

        _shutdown_event.set()

        def _bad_callback():
            raise RuntimeError("callback error")

        # Must not raise
        list(ShutdownAwareIterator(iter(range(5)), on_stop=_bad_callback))

    def test_safe_close_calls_close(self):
        """safe_close() calls .close() on objects that have it."""
        from src.services.graceful_shutdown import safe_close

        closed = []

        class _FakeResource:
            def close(self):
                closed.append(True)

        safe_close(_FakeResource(), name="fake")
        assert closed == [True]

    def test_safe_close_no_close_method(self):
        """safe_close() does nothing on objects without close()."""
        from src.services.graceful_shutdown import safe_close

        safe_close(object(), name="plain")  # must not raise

    def test_safe_close_swallows_close_error(self):
        """safe_close() does not propagate exceptions from close()."""
        from src.services.graceful_shutdown import safe_close

        class _BadClose:
            def close(self):
                raise RuntimeError("boom")

        safe_close(_BadClose())  # must not raise

    def test_close_mixin_idempotent(self):
        """CloseMixin.close() only calls _do_close() once."""
        from src.services.graceful_shutdown import CloseMixin

        call_count = []

        class _Concrete(CloseMixin):
            def __init__(self):
                self._closed = False

            def _do_close(self):
                call_count.append(1)

        obj = _Concrete()
        obj.close()
        obj.close()
        obj.close()
        assert sum(call_count) == 1

    def test_close_mixin_error_suppressed(self):
        """CloseMixin swallows _do_close() errors and still marks _closed."""
        from src.services.graceful_shutdown import CloseMixin

        class _Concrete(CloseMixin):
            def __init__(self):
                self._closed = False

            def _do_close(self):
                raise RuntimeError("teardown failed")

        obj = _Concrete()
        obj.close()  # must not raise
        assert obj._closed is True


# ─────────────────────────────────────────────────────────────────────────────
# P2.11-E: StreamMetadataLogger tests
# ─────────────────────────────────────────────────────────────────────────────


class TestStreamMetadataLogger:
    """Verify log emission and JSON sidecar writing."""

    def test_record_emits_without_sidecar(self):
        """record() works and returns None when no sidecar_dir is set."""
        from src.services.stream_metadata_logger import (
            ExtractionMetadata,
            StreamMetadataLogger,
        )

        sml = StreamMetadataLogger(sidecar_dir=None)
        meta = ExtractionMetadata(
            run_id="test-001",
            source_type="local_file",
            source_path="/tmp/ep.mp4",
            frames_extracted=60,
            wall_duration_s=4.0,
        )
        result = sml.record(meta)
        assert result is None

    def test_record_writes_sidecar(self, tmp_path):
        """record() writes a valid JSON sidecar file."""
        from src.services.stream_metadata_logger import (
            ExtractionMetadata,
            StreamMetadataLogger,
        )

        sidecar_dir = tmp_path / "meta"
        sml = StreamMetadataLogger(sidecar_dir=str(sidecar_dir))
        meta = ExtractionMetadata(
            run_id="run-abc",
            source_type="local_file",
            source_path="/data/ep.mp4",
            source_fps=24.0,
            frames_extracted=60,
            batches_written=1,
            total_batch_bytes=204800,
            wall_duration_s=5.1,
        )
        sidecar_path = sml.record(meta)

        assert sidecar_path is not None
        path = Path(sidecar_path)
        assert path.exists()
        assert path.suffix == ".json"

        with open(path) as fh:
            data = json.load(fh)

        assert data["run_id"] == "run-abc"
        assert data["frames_extracted"] == 60
        assert data["batches_written"] == 1

    def test_sidecar_filename_sanitised(self, tmp_path):
        """Special characters in run_id are replaced with underscores."""
        from src.services.stream_metadata_logger import (
            ExtractionMetadata,
            StreamMetadataLogger,
        )

        sml = StreamMetadataLogger(sidecar_dir=str(tmp_path))
        meta = ExtractionMetadata(run_id="task/2026:07:18")
        sml.record(meta)

        files = list(tmp_path.glob("*_metadata.json"))
        assert len(files) == 1
        assert "/" not in files[0].name
        assert ":" not in files[0].name

    def test_to_dict_is_json_serialisable(self):
        """ExtractionMetadata.to_dict() produces JSON-serialisable output."""
        from src.services.stream_metadata_logger import ExtractionMetadata

        meta = ExtractionMetadata(
            run_id="x",
            source_fps=24.0,
            frames_extracted=100,
            recorded_at=1234567890.0,
        )
        data = meta.to_dict()
        # Must not raise
        json.dumps(data)

    def test_from_extraction_stats_local_file(self):
        """from_extraction_stats() maps ExtractionStats fields correctly."""
        from src.services.frame_extraction import ExtractionStats
        from src.services.frame_sampler import FrameSamplingCalculator
        from src.services.stream_metadata_logger import StreamMetadataLogger

        stats = ExtractionStats(
            file_path="/data/ep.avi",
            frames_extracted=60,
            frames_skipped=1380,
            duration_seconds=4.2,
            source_fps=24.0,
            source_total_frames=1440,
            peak_memory_mb=130.5,
        )
        plan = FrameSamplingCalculator(source_fps=24.0, source_total_frames=1440).compute(1)

        meta = StreamMetadataLogger.from_extraction_stats(
            run_id="ep-001",
            source_type="local_file",
            extraction_stats=stats,
            sampling_plan=plan,
        )

        assert meta.run_id == "ep-001"
        assert meta.source_path == "/data/ep.avi"
        assert meta.frames_extracted == 60
        assert meta.frames_skipped == 1380
        assert meta.source_fps == 24.0
        assert meta.stride == 24
        assert meta.peak_memory_mb == 130.5
        assert meta.extraction_fps == pytest.approx(60 / 4.2, rel=0.01)
        assert meta.error_count == 0

    def test_from_extraction_stats_with_errors(self):
        """from_extraction_stats() captures first error message."""
        from src.services.frame_extraction import ExtractionStats
        from src.services.stream_metadata_logger import StreamMetadataLogger

        stats = ExtractionStats(
            file_path="/data/bad.avi",
            frames_extracted=5,
            errors=["Codec error at frame 6", "Timeout at frame 9"],
        )

        meta = StreamMetadataLogger.from_extraction_stats(
            run_id="bad-run",
            source_type="local_file",
            extraction_stats=stats,
        )

        assert meta.error_count == 2
        assert meta.first_error == "Codec error at frame 6"
