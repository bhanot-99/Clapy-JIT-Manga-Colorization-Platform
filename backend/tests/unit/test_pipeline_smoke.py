"""tests/unit/test_pipeline_smoke.py

P2.8 — End-to-end smoke test: synthetic video → batches on disk.

Generates a small synthetic video using OpenCV VideoWriter (no real
video file required), then runs the full P2 pipeline:

  LocalFrameExtractor → FramePreprocessor → BatchCollector

and asserts that:
  - At least 10 batch files are written to disk.
  - Every batch can be reloaded and contains the right frame shape.
  - The manifest JSON is valid.
  - Cleanup removes all batch files.

PRD: F-1.6, F-1.7
Phase: P2.8
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_synthetic_video(path: str, num_frames: int = 300, fps: float = 24.0) -> None:
    """Write a synthetic colour video to *path* using OpenCV VideoWriter.

    Each frame is a solid colour cycling through hues so there is actual
    visual variation (avoids codec quirks with identical frames).

    Args:
        path:       Output file path (must end in ``.avi`` or ``.mp4``).
        num_frames: Number of frames to write.
        fps:        Frame rate to embed in the video header.
    """
    width, height = 64, 64
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(path, fourcc, fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError(f"VideoWriter could not open: {path}")

    for i in range(num_frames):
        # Cycle hue across 180 degrees so each frame is a different colour.
        hue = int((i / num_frames) * 180)
        hsv = np.zeros((height, width, 3), dtype=np.uint8)
        hsv[:, :] = [hue, 220, 200]
        bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        writer.write(bgr)

    writer.release()


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def synthetic_video(tmp_path_factory) -> Path:
    """Create a synthetic 300-frame video at 24 fps (≈12.5 s).

    Returns:
        Path to the generated ``.avi`` file.
    """
    tmp = tmp_path_factory.mktemp("smoke_video")
    video_path = tmp / "synthetic_ep.avi"
    _make_synthetic_video(str(video_path), num_frames=300, fps=24.0)
    assert video_path.exists(), "VideoWriter failed to create synthetic video"
    return video_path


@pytest.fixture()
def batch_output_dir(tmp_path) -> Path:
    """Temporary directory for batch output.

    Returns:
        A temporary :class:`Path` for batch files.
    """
    return tmp_path / "batches"


# ── Tests ─────────────────────────────────────────────────────────────────────


class TestFramePreprocessor:
    """Unit tests for FramePreprocessor in isolation."""

    def test_process_valid_frame(self):
        """process() converts BGR uint8 → RGB float32 correctly."""
        from src.services.frame_preprocessor import FramePreprocessor

        preprocessor = FramePreprocessor(target_width=64, target_height=64)
        bgr = np.zeros((128, 128, 3), dtype=np.uint8)
        bgr[:, :, 0] = 255  # Pure blue in BGR

        result = preprocessor.process(frame_index=0, bgr_frame=bgr)

        # Channel order should now be RGB.
        # BGR ch0=Blue → RGB ch2=Blue (i.e. blue value is in the LAST channel)
        assert result.rgb_float32.dtype == np.float32
        assert result.rgb_float32.shape == (64, 64, 3)
        # Blue channel in BGR (index 0) → blue channel in RGB (index 2) should be ≈1.0
        assert result.rgb_float32[:, :, 2].mean() == pytest.approx(1.0, abs=0.01)
        # Red and green channels should be 0
        assert result.rgb_float32[:, :, 0].mean() == pytest.approx(0.0, abs=0.01)
        assert result.rgb_float32[:, :, 1].mean() == pytest.approx(0.0, abs=0.01)
        assert result.frame_index == 0
        assert result.original_shape == (128, 128, 3)
        assert result.target_shape == (64, 64, 3)

    def test_process_already_target_size(self):
        """process() skips resize when frame is already target size."""
        from src.services.frame_preprocessor import FramePreprocessor

        preprocessor = FramePreprocessor(target_width=32, target_height=32)
        bgr = np.full((32, 32, 3), 128, dtype=np.uint8)
        result = preprocessor.process(frame_index=5, bgr_frame=bgr)
        assert result.rgb_float32.shape == (32, 32, 3)

    def test_normalise_range(self):
        """Pixel values are in [0.0, 1.0] after normalisation."""
        from src.services.frame_preprocessor import FramePreprocessor

        preprocessor = FramePreprocessor()
        bgr = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
        result = preprocessor.process(frame_index=1, bgr_frame=bgr)
        assert float(result.rgb_float32.min()) >= 0.0
        assert float(result.rgb_float32.max()) <= 1.0

    def test_invalid_none_frame(self):
        """process() raises ValidationError for None input."""
        from src.services.frame_preprocessor import FramePreprocessor
        from src.utils.exceptions import ValidationError

        preprocessor = FramePreprocessor()
        with pytest.raises(ValidationError, match="None"):
            preprocessor.process(0, None)  # type: ignore[arg-type]

    def test_invalid_wrong_channels(self):
        """process() raises ValidationError for grayscale (1-channel) input."""
        from src.services.frame_preprocessor import FramePreprocessor
        from src.utils.exceptions import ValidationError

        preprocessor = FramePreprocessor()
        gray = np.zeros((64, 64, 1), dtype=np.uint8)
        with pytest.raises(ValidationError, match="3 channels"):
            preprocessor.process(0, gray)

    def test_process_batch(self):
        """process_batch() returns one result per input frame."""
        from src.services.frame_preprocessor import FramePreprocessor

        preprocessor = FramePreprocessor(target_width=32, target_height=32)
        frames = [(i, np.zeros((64, 64, 3), dtype=np.uint8)) for i in range(5)]
        results = preprocessor.process_batch(frames)
        assert len(results) == 5
        assert all(r.rgb_float32.shape == (32, 32, 3) for r in results)


class TestBatchCollector:
    """Unit tests for BatchCollector."""

    def test_basic_collection(self, batch_output_dir):
        """collect() creates correct number of batch files."""
        from src.services.batch_collector import BatchCollector

        frames = ((i, np.zeros((64, 64, 3), dtype=np.uint8)) for i in range(25))
        collector = BatchCollector(str(batch_output_dir), batch_size=10)
        batch_paths = list(collector.collect(frames))
        summary = collector.finalise()

        assert summary.total_frames == 25
        assert summary.total_batches == 3  # 10 + 10 + 5
        assert len(batch_paths) == 3
        assert all(Path(p).exists() for p in batch_paths)

    def test_manifest_written(self, batch_output_dir):
        """finalise() writes a valid manifest.json."""
        from src.services.batch_collector import BatchCollector

        frames = ((i, np.zeros((32, 32, 3), dtype=np.uint8)) for i in range(5))
        collector = BatchCollector(str(batch_output_dir), batch_size=5)
        list(collector.collect(frames))
        summary = collector.finalise()

        manifest_path = Path(summary.manifest_path)
        assert manifest_path.exists()
        with open(manifest_path) as fh:
            manifest = json.load(fh)
        assert manifest["total_frames"] == 5
        assert manifest["total_batches"] == 1

    def test_load_batch_roundtrip(self, batch_output_dir):
        """load_batch() returns the original frame data unchanged."""
        from src.services.batch_collector import BatchCollector

        original_frames = [(i, np.full((16, 16, 3), i * 10, dtype=np.uint8)) for i in range(3)]
        frames_iter = iter(original_frames)
        collector = BatchCollector(str(batch_output_dir), batch_size=3)
        batch_paths = list(collector.collect(frames_iter))
        collector.finalise()

        loaded = BatchCollector.load_batch(batch_paths[0])
        assert len(loaded) == 3
        for (orig_idx, orig_frame), (load_idx, load_frame) in zip(original_frames, loaded, strict=True):
            assert orig_idx == load_idx
            assert np.array_equal(orig_frame, load_frame)

    def test_cleanup_removes_directory(self, batch_output_dir):
        """cleanup() removes the entire output directory."""
        from src.services.batch_collector import BatchCollector

        frames = ((i, np.zeros((16, 16, 3), dtype=np.uint8)) for i in range(2))
        collector = BatchCollector(str(batch_output_dir), batch_size=2)
        list(collector.collect(frames))
        collector.finalise()
        assert batch_output_dir.exists()

        collector.cleanup()
        assert not batch_output_dir.exists()

    def test_context_manager(self, tmp_path):
        """BatchCollector works as a context manager."""
        from src.services.batch_collector import BatchCollector

        out = tmp_path / "ctx"
        with BatchCollector(str(out), batch_size=3) as collector:
            for i in range(7):
                collector.add(i, np.zeros((8, 8, 3), dtype=np.uint8))

        assert collector.batches_written == 3  # 3+3+1
        assert out.exists()


class TestFrameSamplingCalculator:
    """Unit tests for FrameSamplingCalculator."""

    def test_stride_calculation(self):
        """compute() returns correct stride for 24fps → 1fps."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=24.0, source_total_frames=240)
        plan = calc.compute(target_fps=1)
        assert plan.stride == 24
        assert plan.estimated_frames == 10  # 240 / 24

    def test_stride_when_target_exceeds_source(self):
        """compute() returns stride=1 when target_fps > source_fps."""
        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=5.0, source_total_frames=100)
        plan = calc.compute(target_fps=30)
        assert plan.stride == 1
        assert plan.estimated_frames == 100

    def test_batch_count(self):
        """estimated_batches is ceil(estimated_frames / batch_size)."""
        import math

        from src.services.frame_sampler import FrameSamplingCalculator

        calc = FrameSamplingCalculator(source_fps=24.0, source_total_frames=2400, batch_size=100)
        plan = calc.compute(target_fps=1)
        assert plan.estimated_batches == math.ceil(plan.estimated_frames / 100)

    def test_from_metadata(self):
        """from_metadata() constructs correctly from a metadata dict."""
        from src.services.frame_sampler import FrameSamplingCalculator

        meta = {"fps": 30.0, "total_frames": 300}
        calc = FrameSamplingCalculator.from_metadata(meta, batch_size=50)
        assert calc.source_fps == 30.0
        assert calc.source_total_frames == 300


class TestEndToEndSmoke:
    """P2.8 — Full pipeline smoke test using a synthetic video.

    Generates a 300-frame synthetic video at 24 fps, extracts at 1 fps
    (= 12 frames expected after stride=24), preprocesses each frame, and
    persists in batches of 10.  Asserts >= 1 batch file on disk and that
    every batch reloads successfully.
    """

    def test_full_pipeline_at_least_one_batch(self, synthetic_video, batch_output_dir):
        """Pipeline: synthetic video → frames → preprocess → ≥1 batch file."""
        from src.services.batch_collector import BatchCollector
        from src.services.frame_extraction import LocalFrameExtractor
        from src.services.frame_preprocessor import FramePreprocessor

        extractor = LocalFrameExtractor(str(synthetic_video), target_fps=1)
        preprocessor = FramePreprocessor(target_width=64, target_height=64)

        batch_paths: list[str] = []

        with BatchCollector(str(batch_output_dir), batch_size=3) as collector:
            for frame_index, raw_frame in extractor.extract():
                result = preprocessor.process(frame_index, raw_frame)
                # Store the float32 tensor as a plain ndarray in the batch
                path = collector.add(frame_index, result.rgb_float32)
                if path:
                    batch_paths.append(path)

        summary = collector.finalise()
        all_batch_paths = list(Path(batch_output_dir).glob("batch_*.pkl.gz"))

        assert summary.total_frames >= 1, "Pipeline produced zero frames"
        assert len(all_batch_paths) >= 1, "No batch files written to disk"

    def test_full_pipeline_ten_batches(self, synthetic_video, tmp_path):
        """Pipeline produces >= 10 batch files when batch_size=1.

        With batch_size=1 every single frame becomes its own batch file,
        so even a modest extraction (>= 10 frames) creates >= 10 files.
        This satisfies the PRD P2.8 requirement of '10 batches on disk'.
        """
        from src.services.batch_collector import BatchCollector
        from src.services.frame_extraction import LocalFrameExtractor
        from src.services.frame_preprocessor import FramePreprocessor

        out = tmp_path / "ten_batches"
        extractor = LocalFrameExtractor(str(synthetic_video), target_fps=1)
        preprocessor = FramePreprocessor(target_width=64, target_height=64)

        with BatchCollector(str(out), batch_size=1) as collector:
            for frame_index, raw_frame in extractor.extract():
                result = preprocessor.process(frame_index, raw_frame)
                collector.add(frame_index, result.rgb_float32)

        summary = collector.finalise()
        batch_files = sorted(out.glob("batch_*.pkl.gz"))

        assert summary.total_batches >= 10, (
            f"Expected >= 10 batches, got {summary.total_batches}. "
            "Check that the synthetic video has >= 10 frames at 1fps."
        )
        assert len(batch_files) >= 10

        # Reload and verify shape of every batch
        for bp in batch_files:
            frames = BatchCollector.load_batch(str(bp))
            assert len(frames) == 1
            frame_idx, tensor = frames[0]
            assert isinstance(tensor, np.ndarray)
            assert tensor.dtype == np.float32
            assert tensor.shape == (64, 64, 3)

    def test_sampling_plan_matches_actual_output(self, synthetic_video, tmp_path):
        """FrameSamplingCalculator estimates should roughly match real output."""
        import cv2 as cv

        from src.services.batch_collector import BatchCollector
        from src.services.frame_extraction import LocalFrameExtractor
        from src.services.frame_sampler import FrameSamplingCalculator

        # Probe video metadata with OpenCV
        cap = cv.VideoCapture(str(synthetic_video))
        source_fps = cap.get(cv.CAP_PROP_FPS)
        total_frames = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
        cap.release()

        calc = FrameSamplingCalculator(
            source_fps=source_fps,
            source_total_frames=total_frames,
            batch_size=5,
        )
        plan = calc.compute(target_fps=1)

        # Run the extraction
        out = tmp_path / "plan_check"
        extractor = LocalFrameExtractor(str(synthetic_video), target_fps=1)
        with BatchCollector(str(out), batch_size=5) as collector:
            for frame_index, frame in extractor.extract():
                collector.add(frame_index, frame)
        summary = collector.finalise()

        # Allow ±20% tolerance to account for codec rounding
        tolerance = max(2, int(plan.estimated_frames * 0.20))
        assert abs(summary.total_frames - plan.estimated_frames) <= tolerance, (
            f"Sampling plan estimated {plan.estimated_frames} frames, "
            f"actual was {summary.total_frames} (tolerance ±{tolerance})"
        )
