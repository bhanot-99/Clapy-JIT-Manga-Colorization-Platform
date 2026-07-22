"""tests/unit/test_phase4_partial.py

Targeted tests for the Phase 4 (Core JIT Inference Wrapper) steps built so
far — P4.1 through P4.7:
  - ModelLoader: CPU fallback, CUDA-OOM fallback, caching (P4.1).
  - GPUMonitor: threshold classification, CPU-only sampling (P4.2).
  - InferencePipeline: state machine transitions with fake stages (P4.3).
  - PanelDetector: box extraction, whole-image fallback (P4.4).
  - TextProtector: mask construction, white overlay, missing-binary error (P4.5).
  - ScreentoneFilter: detection + FFT defog on synthetic patterns (P4.6).
  - ConditioningMerger: palette-aware prompt building (P4.7).

Deliberately excluded: any test that would require downloading the real
multi-gigabyte SDXL/ControlNet/YOLOv8 checkpoints, or a live CUDA OOM.
Those default (real) code paths in ModelLoader/PanelDetector are exercised
via injected fakes instead — the same dependency-injection pattern
LoRATrainer established in Phase 3. The `tesseract` system binary is not
installed in this environment (see memory.md Open Issues), so
TextProtector's OCR call is monkeypatched rather than exercised for real.

This is a partial file, not the phase's P4.14 "Tests: each stage
independently, full pipeline on 1 page" deliverable — P4.8-P4.14
(diffusion inference, page assembly, image encoding, MangaDex client,
failure recovery, audit logging, full-pipeline test) are not yet built.

PRD: F-2.1, F-2.2, F-2.3, F-2.4, F-2.5, F-2.6, F-2.7
Phase: P4.1-P4.7
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest
import torch

from src.services.conditioning import ConditioningBundle, ConditioningMerger
from src.services.dna_serializer import DNAMetadata, DominantColor
from src.services.gpu_monitor import GPUMemoryLevel, GPUMonitor
from src.services.inference_pipeline import (
    InferenceContext,
    InferencePipeline,
    PanelState,
    PipelineState,
)
from src.services.model_loader import ModelLoader
from src.services.panel_detection import PanelBoundingBox, PanelDetectionResult, PanelDetector
from src.services.screentone_filter import ScreentoneFilter
from src.services.text_protection import TextProtector
from src.utils.exceptions import GPUError, InferenceError, ValidationError

# ── Fixtures / helpers ───────────────────────────────────────────────────────


def _solid_rgb(color: tuple[int, int, int], size: int = 64) -> np.ndarray:
    """Build a smooth, solid-color uint8 RGB image (no screentone texture)."""
    frame = np.zeros((size, size, 3), dtype=np.uint8)
    frame[:, :] = color
    return frame


def _checkerboard_gray(size: int = 64, period: int = 2) -> np.ndarray:
    """Build a high-frequency checkerboard pattern — a stand-in for screentone dots."""
    idx = np.arange(size)
    row_bit = (idx // period) % 2
    board = np.logical_xor.outer(row_bit, row_bit).astype(np.uint8) * 255
    return board


def _style_vector(anime_id: str = "bluelock") -> DNAMetadata:
    """Build a minimal valid DNAMetadata for conditioning/pipeline tests."""
    return DNAMetadata(
        anime_id=anime_id,
        dominant_colors=[
            DominantColor(hex_code="#112233", rgb=(17, 34, 51), cluster_size=100, dominance_rank=1),
            DominantColor(hex_code="#445566", rgb=(68, 85, 102), cluster_size=80, dominance_rank=2),
            DominantColor(
                hex_code="#778899", rgb=(119, 136, 153), cluster_size=60, dominance_rank=3
            ),
            DominantColor(
                hex_code="#aabbcc", rgb=(170, 187, 204), cluster_size=40, dominance_rank=4
            ),
        ],
        n_clusters=4,
        requested_clusters=4,
        total_frames=10,
        memory_reduced=False,
        extraction_timestamp="2026-07-22T00:00:00+00:00",
    )


# ── ScreentoneFilter (P4.6) ──────────────────────────────────────────────────


class TestScreentoneFilter:
    """P4.6 — FFT high-pass detection + Gaussian blur defog."""

    def test_smooth_image_not_detected_and_unchanged(self) -> None:
        filt = ScreentoneFilter()
        image = _solid_rgb((120, 130, 140))

        result = filt.apply(image)

        assert result.screentone_detected is False
        assert np.array_equal(result.filtered, image)

    def test_checkerboard_detected_as_screentone(self) -> None:
        filt = ScreentoneFilter(detection_threshold=0.1)
        image = _checkerboard_gray(size=64, period=2)

        result = filt.apply(image)

        assert result.screentone_detected is True
        assert result.energy_ratio > 0.1

    def test_defog_reduces_high_frequency_energy(self) -> None:
        filt = ScreentoneFilter(detection_threshold=0.1)
        image = _checkerboard_gray(size=64, period=2)

        result = filt.apply(image)
        ratio_after = filt._high_frequency_energy_ratio(result.filtered.astype(np.float32))
        ratio_before = filt._high_frequency_energy_ratio(image.astype(np.float32))

        assert ratio_after < ratio_before

    def test_output_shape_and_dtype_preserved(self) -> None:
        filt = ScreentoneFilter(detection_threshold=0.1)
        image = _checkerboard_gray(size=32, period=2)

        result = filt.apply(image)

        assert result.filtered.shape == image.shape
        assert result.filtered.dtype == image.dtype

    def test_color_image_processed_per_channel(self) -> None:
        filt = ScreentoneFilter(detection_threshold=0.1)
        base = _checkerboard_gray(size=32, period=2)
        color = np.stack([base, base, base], axis=-1)

        result = filt.apply(color)

        assert result.filtered.shape == color.shape

    def test_rejects_none_image(self) -> None:
        filt = ScreentoneFilter()
        with pytest.raises(ValidationError):
            filt.apply(None)  # type: ignore[arg-type]

    def test_rejects_too_small_image(self) -> None:
        filt = ScreentoneFilter()
        with pytest.raises(ValidationError):
            filt.apply(np.zeros((4, 4), dtype=np.uint8))

    def test_rejects_invalid_cutoff_ratio(self) -> None:
        with pytest.raises(ValidationError):
            ScreentoneFilter(high_pass_cutoff_ratio=1.5)


# ── GPUMonitor (P4.2) ────────────────────────────────────────────────────────


class TestGPUMonitor:
    """P4.2 — threshold classification and CPU-only sampling."""

    def test_classify_ok_below_warning(self) -> None:
        assert GPUMonitor._classify(0.5, 0.85, 0.95) is GPUMemoryLevel.OK

    def test_classify_warning_at_threshold(self) -> None:
        assert GPUMonitor._classify(0.85, 0.85, 0.95) is GPUMemoryLevel.WARNING

    def test_classify_critical_at_threshold(self) -> None:
        assert GPUMonitor._classify(0.95, 0.85, 0.95) is GPUMemoryLevel.CRITICAL

    def test_classify_critical_above_threshold(self) -> None:
        assert GPUMonitor._classify(0.999, 0.85, 0.95) is GPUMemoryLevel.CRITICAL

    def test_rejects_warning_threshold_ge_critical(self) -> None:
        with pytest.raises(ValueError):
            GPUMonitor(warning_threshold=0.9, critical_threshold=0.9)

    def test_sample_on_cpu_only_returns_ok(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monitor = GPUMonitor()

        status = monitor.sample()

        assert status.device == "cpu"
        assert status.level is GPUMemoryLevel.OK
        assert status.allocated_bytes == 0

    def test_sample_reports_warning_level(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
        monkeypatch.setattr(torch.cuda, "memory_allocated", lambda idx=0: 85)
        monkeypatch.setattr(torch.cuda, "memory_reserved", lambda idx=0: 90)
        fake_props = MagicMock(total_memory=100)
        monkeypatch.setattr(torch.cuda, "get_device_properties", lambda idx=0: fake_props)

        monitor = GPUMonitor(warning_threshold=0.8, critical_threshold=0.95)
        status = monitor.sample()

        assert status.level is GPUMemoryLevel.WARNING
        assert status.utilization == pytest.approx(0.85)

    def test_empty_cache_is_noop_without_cuda(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monitor = GPUMonitor()
        monitor.empty_cache()  # must not raise


# ── ConditioningMerger (P4.7) ────────────────────────────────────────────────


class TestConditioningMerger:
    """P4.7 — lineart + LoRA style vector + IP-Adapter reference merger."""

    def test_build_bundle_without_lora_or_reference(self) -> None:
        merger = ConditioningMerger()
        panel = _solid_rgb((10, 20, 30))

        bundle = merger.build(panel_image=panel, style_vector=_style_vector())

        assert isinstance(bundle, ConditioningBundle)
        assert bundle.lora_path is None
        assert bundle.lora_scale == 0.0
        assert bundle.ip_adapter_image is None
        assert bundle.ip_adapter_scale == 0.0
        assert "#112233" in bundle.prompt

    def test_build_bundle_with_lora_and_reference(self) -> None:
        merger = ConditioningMerger(lora_scale=0.7, ip_adapter_scale=0.5)
        panel = _solid_rgb((10, 20, 30))
        reference = _solid_rgb((40, 50, 60))

        bundle = merger.build(
            panel_image=panel,
            style_vector=_style_vector(),
            lora_path="/lora/bluelock.safetensors",
            reference_panel=reference,
        )

        assert bundle.lora_path == "/lora/bluelock.safetensors"
        assert bundle.lora_scale == 0.7
        assert bundle.ip_adapter_image is reference
        assert bundle.ip_adapter_scale == 0.5

    def test_prompt_uses_only_top_n_colors(self) -> None:
        merger = ConditioningMerger()
        bundle = merger.build(panel_image=_solid_rgb((0, 0, 0)), style_vector=_style_vector())

        assert "#aabbcc" not in bundle.prompt  # rank 4, excluded from top-3

    def test_rejects_non_ndarray_panel(self) -> None:
        merger = ConditioningMerger()
        with pytest.raises(ValidationError):
            merger.build(panel_image="not an array", style_vector=_style_vector())  # type: ignore[arg-type]


# ── PanelDetector (P4.4) ─────────────────────────────────────────────────────


class _FakeBoxes:
    def __init__(self, xyxy: list[list[float]], conf: list[float]) -> None:
        self.xyxy = xyxy
        self.conf = conf


class _FakeYOLOResult:
    def __init__(self, boxes: _FakeBoxes | None) -> None:
        self.boxes = boxes


class _FakeYOLOModel:
    def __init__(
        self, results: list[_FakeYOLOResult] | None = None, raises: Exception | None = None
    ) -> None:
        self._results = results or []
        self._raises = raises

    def predict(
        self, image: Any, conf: float = 0.25, verbose: bool = False
    ) -> list[_FakeYOLOResult]:
        if self._raises is not None:
            raise self._raises
        return self._results


class TestPanelDetector:
    """P4.4 — YOLOv8 box extraction and whole-image fallback."""

    def test_detect_extracts_boxes_sorted_by_confidence(self) -> None:
        boxes = _FakeBoxes(xyxy=[[0, 0, 10, 10], [5, 5, 20, 20]], conf=[0.4, 0.9])
        model = _FakeYOLOModel(results=[_FakeYOLOResult(boxes)])
        detector = PanelDetector(model=model)
        image = _solid_rgb((1, 2, 3))

        result = detector.detect(image)

        assert result.fallback_used is False
        assert len(result.panels) == 2
        assert result.panels[0].confidence == pytest.approx(0.9)
        assert result.panels[0].panel_index == 0

    def test_detect_falls_back_when_no_boxes_found(self) -> None:
        model = _FakeYOLOModel(results=[_FakeYOLOResult(_FakeBoxes(xyxy=[], conf=[]))])
        detector = PanelDetector(model=model)
        image = _solid_rgb((1, 2, 3), size=32)

        result = detector.detect(image)

        assert result.fallback_used is True
        assert len(result.panels) == 1
        assert result.panels[0] == PanelBoundingBox(
            panel_index=0, x1=0, y1=0, x2=32, y2=32, confidence=0.0
        )

    def test_detect_falls_back_on_model_exception(self) -> None:
        model = _FakeYOLOModel(raises=RuntimeError("model exploded"))
        detector = PanelDetector(model=model)
        image = _solid_rgb((1, 2, 3), size=16)

        result = detector.detect(image)

        assert result.fallback_used is True
        assert result.panels[0].x2 == 16

    def test_detect_rejects_invalid_image(self) -> None:
        detector = PanelDetector(model=_FakeYOLOModel())
        with pytest.raises(ValidationError):
            detector.detect(np.zeros((10, 10), dtype=np.uint8))  # missing channel dim


# ── ModelLoader (P4.1) ───────────────────────────────────────────────────────


class _FakePipeline:
    def __init__(self, oom_on_cuda: bool = False) -> None:
        self.oom_on_cuda = oom_on_cuda
        self.to_calls: list[tuple[Any, ...]] = []

    def to(self, *args: Any) -> _FakePipeline:
        self.to_calls.append(args)
        if self.oom_on_cuda and args and args[0] == "cuda":
            raise torch.cuda.OutOfMemoryError("fake cuda oom")
        return self


class TestModelLoader:
    """P4.1 — CPU fallback, CUDA-OOM fallback, and per-instance caching."""

    def test_loads_on_cpu_when_no_cuda(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        fake = _FakePipeline()
        loader = ModelLoader(pipeline_factory=lambda: fake)

        pipeline = loader.load_diffusion_pipeline()

        assert pipeline is fake
        assert loader.pipeline_device == "cpu"
        assert loader.pipeline_dtype == "float32"

    def test_falls_back_to_cpu_on_cuda_oom(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
        monkeypatch.setattr(torch.cuda, "empty_cache", lambda: None)
        fake = _FakePipeline(oom_on_cuda=True)
        loader = ModelLoader(pipeline_factory=lambda: fake)

        pipeline = loader.load_diffusion_pipeline()

        assert pipeline is fake
        assert loader.pipeline_device == "cpu"
        assert ("cuda", torch.float16) in fake.to_calls

    def test_uses_cuda_when_available(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
        fake = _FakePipeline(oom_on_cuda=False)
        loader = ModelLoader(pipeline_factory=lambda: fake)

        loader.load_diffusion_pipeline()

        assert loader.pipeline_device == "cuda"
        assert loader.pipeline_dtype == "float16"

    def test_caches_pipeline_across_calls(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        call_count = 0

        def factory() -> _FakePipeline:
            nonlocal call_count
            call_count += 1
            return _FakePipeline()

        loader = ModelLoader(pipeline_factory=factory)
        loader.load_diffusion_pipeline()
        loader.load_diffusion_pipeline()

        assert call_count == 1

    def test_force_reload_rebuilds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        call_count = 0

        def factory() -> _FakePipeline:
            nonlocal call_count
            call_count += 1
            return _FakePipeline()

        loader = ModelLoader(pipeline_factory=factory)
        loader.load_diffusion_pipeline()
        loader.load_diffusion_pipeline(force_reload=True)

        assert call_count == 2

    def test_unrecoverable_cpu_failure_raises_gpu_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)

        class _BrokenPipeline:
            def to(self, *args: Any) -> None:
                raise RuntimeError("disk full, cannot even load on CPU")

        loader = ModelLoader(pipeline_factory=lambda: _BrokenPipeline())

        with pytest.raises(GPUError):
            loader.load_diffusion_pipeline()

    def test_load_panel_detector_caches(self) -> None:
        call_count = 0

        def factory() -> _FakeYOLOModel:
            nonlocal call_count
            call_count += 1
            return _FakeYOLOModel()

        loader = ModelLoader(yolo_factory=factory)
        loader.load_panel_detector()
        loader.load_panel_detector()

        assert call_count == 1

    def test_unload_clears_cache(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        loader = ModelLoader(pipeline_factory=lambda: _FakePipeline())
        loader.load_diffusion_pipeline()

        loader.unload()

        assert loader.pipeline_device is None


# ── TextProtector (P4.5) ─────────────────────────────────────────────────────


class TestTextProtector:
    """P4.5 — mask construction and white overlay (OCR call monkeypatched;
    the `tesseract` system binary is not installed in this environment)."""

    def test_detect_and_mask_builds_dilated_mask(self, monkeypatch: pytest.MonkeyPatch) -> None:
        protector = TextProtector(min_confidence=50.0, dilation_px=2)
        fake_data = {
            "text": ["Hello", "", "world"],
            "conf": [90, -1, 80],
            "left": [5, 0, 20],
            "top": [5, 0, 5],
            "width": [10, 0, 10],
            "height": [8, 0, 8],
        }
        monkeypatch.setattr(protector, "_run_ocr", lambda image: fake_data)
        image = _solid_rgb((255, 255, 255), size=32)

        result = protector.detect_and_mask(image)

        assert result.text_detected is True
        assert len(result.regions) == 2
        assert result.mask.shape == (32, 32)
        assert result.mask[7, 8] == 255  # inside the first (dilated) region

    def test_detect_and_mask_no_text_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        protector = TextProtector()
        fake_data = {
            "text": [""],
            "conf": [-1],
            "left": [0],
            "top": [0],
            "width": [0],
            "height": [0],
        }
        monkeypatch.setattr(protector, "_run_ocr", lambda image: fake_data)
        image = _solid_rgb((255, 255, 255), size=16)

        result = protector.detect_and_mask(image)

        assert result.text_detected is False
        assert not result.mask.any()

    def test_low_confidence_region_discarded(self, monkeypatch: pytest.MonkeyPatch) -> None:
        protector = TextProtector(min_confidence=60.0)
        fake_data = {
            "text": ["noise"],
            "conf": [30],
            "left": [0],
            "top": [0],
            "width": [5],
            "height": [5],
        }
        monkeypatch.setattr(protector, "_run_ocr", lambda image: fake_data)

        result = protector.detect_and_mask(_solid_rgb((0, 0, 0), size=16))

        assert result.text_detected is False

    def test_apply_white_overlay(self) -> None:
        image = _solid_rgb((0, 0, 0), size=8)
        mask = np.zeros((8, 8), dtype=np.uint8)
        mask[2:4, 2:4] = 255

        overlay = TextProtector.apply_white_overlay(image, mask)

        assert (overlay[2:4, 2:4] == 255).all()
        assert (overlay[0, 0] == 0).all()

    def test_apply_white_overlay_rejects_shape_mismatch(self) -> None:
        image = _solid_rgb((0, 0, 0), size=8)
        mask = np.zeros((4, 4), dtype=np.uint8)
        with pytest.raises(ValidationError):
            TextProtector.apply_white_overlay(image, mask)


# ── InferencePipeline (P4.3) ─────────────────────────────────────────────────


class _FakePanelDetector:
    def __init__(self, panels: list[PanelBoundingBox]) -> None:
        self._panels = panels

    def detect(self, image: Any) -> PanelDetectionResult:
        return PanelDetectionResult(
            panels=self._panels, fallback_used=False, image_shape=image.shape
        )


class _FakeTextProtector:
    def detect_and_mask(self, image: Any) -> Any:
        from src.services.text_protection import TextMaskResult

        return TextMaskResult(
            mask=np.zeros(image.shape[:2], dtype=np.uint8), regions=[], text_detected=False
        )


class _FakeScreentoneFilter:
    def apply(self, image: Any) -> Any:
        from src.services.screentone_filter import ScreentoneFilterResult

        return ScreentoneFilterResult(filtered=image, screentone_detected=False, energy_ratio=0.0)


class TestInferencePipeline:
    """P4.3 — state machine transitions with fake stage implementations."""

    def _make_context(self) -> InferenceContext:
        return InferenceContext(
            anime_id="bluelock",
            chapter="5",
            page="1",
            page_image=_solid_rgb((10, 10, 10), size=32),
            style_vector=_style_vector(),
        )

    def _make_pipeline(
        self, diffusion_fn: Any = None, post_process_fn: Any = None
    ) -> InferencePipeline:
        panels = [PanelBoundingBox(panel_index=0, x1=0, y1=0, x2=16, y2=16, confidence=0.9)]
        return InferencePipeline(
            panel_detector=_FakePanelDetector(panels),
            text_protector=_FakeTextProtector(),
            screentone_filter=_FakeScreentoneFilter(),
            conditioner=ConditioningMerger(),
            diffusion_fn=diffusion_fn,
            post_process_fn=post_process_fn,
        )

    def test_run_without_diffusion_fn_raises_and_marks_failed(self) -> None:
        pipeline = self._make_pipeline()
        context = self._make_context()

        with pytest.raises(InferenceError):
            pipeline.run(context)

        assert context.state is PipelineState.FAILED
        assert context.error is not None
        # earlier stages still completed successfully before the seam was hit
        assert len(context.panels) == 1
        assert context.panels[0].conditioning is not None

    def test_run_completes_with_both_seams_provided(self) -> None:
        def diffusion_fn(panel_state: PanelState, ctx: InferenceContext) -> np.ndarray:
            return panel_state.conditioning.control_image  # type: ignore[union-attr]

        def post_process_fn(ctx: InferenceContext) -> np.ndarray:
            return ctx.page_image

        pipeline = self._make_pipeline(diffusion_fn=diffusion_fn, post_process_fn=post_process_fn)
        context = self._make_context()

        result = pipeline.run(context)

        assert result.state is PipelineState.COMPLETED
        assert result.final_page is not None
        assert result.panels[0].colorized is not None

    def test_run_without_post_process_fn_raises_after_inference(self) -> None:
        def diffusion_fn(panel_state: PanelState, ctx: InferenceContext) -> np.ndarray:
            return panel_state.conditioning.control_image  # type: ignore[union-attr]

        pipeline = self._make_pipeline(diffusion_fn=diffusion_fn)
        context = self._make_context()

        with pytest.raises(InferenceError):
            pipeline.run(context)

        assert context.state is PipelineState.FAILED
        assert context.panels[0].colorized is not None  # INFERENCE did complete

    def test_run_rejects_invalid_page_image(self) -> None:
        pipeline = self._make_pipeline()
        context = self._make_context()
        context.page_image = np.zeros((10, 10), dtype=np.uint8)  # missing channel dim

        with pytest.raises(ValidationError):
            pipeline.run(context)
