"""tests/unit/test_phase4_completion.py

P4.14 — Targeted tests for the rest of Phase 4 (P4.8-P4.13), plus a full
end-to-end pipeline run on one synthetic page:
  - derive_seed: determinism (P4.8).
  - DiffusionInference: deterministic seeding, OOM retry, LoRA/IP-Adapter
    kwargs wiring — all via an injected fake SDXL pipeline (P4.8).
  - PageAssembler: panel pasting, resize-on-mismatch, text restoration,
    unsharp mask (P4.9).
  - ImageEncoder: WebP round-trip, quality affects size, target-range
    flag (P4.10).
  - MangaDexClient: @Home resolution + page fetch via httpx.MockTransport
    (no real network), rate limiting (P4.11).
  - Partial failure recovery: per-panel retry then B&W fallback (P4.12).
  - log_inference_result: audit_logs row shape for completed/failed runs (P4.13).
  - TestFullPipelineOnOnePage: every P4.1-P4.10 stage wired together for
    real (only the SDXL/YOLO model constructors are faked, to avoid
    multi-GB downloads), run end-to-end on one synthetic page, then
    WebP-encoded — the phase's "full pipeline on 1 page" deliverable.

Combined with test_phase4_partial.py (P4.1-P4.7), this closes out
Phase 4's test coverage.

PRD: F-2.8, F-2.9, F-2.10, F-4.2, F-2.11, F-1.5
Phase: P4.8-P4.14
"""

from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import numpy as np
import pytest
import torch
from PIL import Image

from src.services.conditioning import ConditioningMerger
from src.services.diffusion_inference import DiffusionInference
from src.services.dna_serializer import DNAMetadata, DominantColor
from src.services.image_encoder import ImageEncoder
from src.services.inference_audit import log_inference_result
from src.services.inference_pipeline import (
    InferenceContext,
    InferencePipeline,
    PanelState,
    PipelineState,
)
from src.services.mangadex_client import MangaDexClient, _MinuteRateLimiter
from src.services.model_loader import ModelLoader
from src.services.page_assembly import PageAssembler
from src.services.panel_detection import PanelBoundingBox, PanelDetectionResult, PanelDetector
from src.services.screentone_filter import ScreentoneFilter
from src.services.text_protection import TextMaskResult, TextProtector
from src.utils.exceptions import ExternalAPIError, GPUError, InferenceError, ValidationError
from src.utils.hashing import derive_seed

# ── Fixtures / helpers ───────────────────────────────────────────────────────


def _solid_rgb(color: tuple[int, int, int], size: int = 32) -> np.ndarray:
    frame = np.zeros((size, size, 3), dtype=np.uint8)
    frame[:, :] = color
    return frame


def _style_vector(anime_id: str = "bluelock") -> DNAMetadata:
    return DNAMetadata(
        anime_id=anime_id,
        dominant_colors=[
            DominantColor(hex_code="#112233", rgb=(17, 34, 51), cluster_size=100, dominance_rank=1),
            DominantColor(hex_code="#445566", rgb=(68, 85, 102), cluster_size=80, dominance_rank=2),
        ],
        n_clusters=2,
        requested_clusters=2,
        total_frames=10,
        memory_reduced=False,
        extraction_timestamp="2026-07-22T00:00:00+00:00",
    )


def _bundle(**overrides: Any) -> Any:
    defaults: dict[str, Any] = dict(
        panel_image=_solid_rgb((10, 20, 30), size=16),
        style_vector=_style_vector(),
    )
    defaults.update(overrides)
    return ConditioningMerger().build(**defaults)


# ── derive_seed (P4.8) ───────────────────────────────────────────────────────


class TestDeriveSeed:
    def test_same_inputs_same_seed(self) -> None:
        assert derive_seed("bluelock", "5", "1", 0) == derive_seed("bluelock", "5", "1", 0)

    def test_different_panel_different_seed(self) -> None:
        assert derive_seed("bluelock", "5", "1", 0) != derive_seed("bluelock", "5", "1", 1)

    def test_different_anime_different_seed(self) -> None:
        assert derive_seed("bluelock", "5", "1", 0) != derive_seed("jujutsu", "5", "1", 0)

    def test_seed_in_valid_range(self) -> None:
        seed = derive_seed("bluelock", "5", "1", 0)
        assert 0 <= seed < 2**63


# ── DiffusionInference (P4.8) ─────────────────────────────────────────────────


class _FakeSDXLPipeline:
    def __init__(self, oom_first_n: int = 0) -> None:
        self._oom_first_n = oom_first_n
        self.calls: list[dict[str, Any]] = []
        self.lora_loaded: str | None = None
        self.ip_adapter_scale_set: float | None = None

    def __call__(self, **kwargs: Any) -> Any:
        if len(self.calls) < self._oom_first_n:
            self.calls.append(kwargs)
            raise torch.cuda.OutOfMemoryError("fake cuda oom")
        self.calls.append(kwargs)
        h, w = np.array(kwargs["image"]).shape[:2]
        image = np.full((h, w, 3), 111, dtype=np.uint8)
        return SimpleNamespace(images=[image])

    def load_lora_weights(self, path: str) -> None:
        self.lora_loaded = path

    def set_ip_adapter_scale(self, scale: float) -> None:
        self.ip_adapter_scale_set = scale

    def to(self, *args: Any) -> _FakeSDXLPipeline:
        return self


class TestDiffusionInference:
    """P4.8 — deterministic seeding, OOM retry, LoRA/IP-Adapter kwargs."""

    def test_result_seed_matches_derive_seed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        loader = ModelLoader(pipeline_factory=lambda: _FakeSDXLPipeline())
        inference = DiffusionInference(model_loader=loader)

        result = inference.colorize_panel("bluelock", "5", "1", 0, _bundle())

        assert result.seed == derive_seed("bluelock", "5", "1", 0)
        assert result.oom_retried is False
        assert result.device == "cpu"

    def test_oom_retries_at_reduced_steps(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monkeypatch.setattr(torch.cuda, "empty_cache", lambda: None)
        fake_pipeline = _FakeSDXLPipeline(oom_first_n=1)
        loader = ModelLoader(pipeline_factory=lambda: fake_pipeline)
        inference = DiffusionInference(
            model_loader=loader, num_inference_steps=30, oom_retry_steps=15
        )

        result = inference.colorize_panel("bluelock", "5", "1", 0, _bundle())

        assert result.oom_retried is True
        assert result.steps_used == 15
        assert len(fake_pipeline.calls) == 2

    def test_double_oom_raises_gpu_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monkeypatch.setattr(torch.cuda, "empty_cache", lambda: None)
        fake_pipeline = _FakeSDXLPipeline(oom_first_n=99)
        loader = ModelLoader(pipeline_factory=lambda: fake_pipeline)
        inference = DiffusionInference(model_loader=loader)

        with pytest.raises(GPUError):
            inference.colorize_panel("bluelock", "5", "1", 0, _bundle())

    def test_lora_and_ip_adapter_kwargs_wired_when_present(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        fake_pipeline = _FakeSDXLPipeline()
        loader = ModelLoader(pipeline_factory=lambda: fake_pipeline)
        inference = DiffusionInference(model_loader=loader)
        bundle = _bundle(
            lora_path="/lora/bluelock.safetensors",
            reference_panel=_solid_rgb((5, 5, 5), size=16),
        )

        inference.colorize_panel("bluelock", "5", "1", 0, bundle)

        assert fake_pipeline.lora_loaded == "/lora/bluelock.safetensors"
        assert fake_pipeline.ip_adapter_scale_set == bundle.ip_adapter_scale
        assert "cross_attention_kwargs" in fake_pipeline.calls[0]
        assert "ip_adapter_image" in fake_pipeline.calls[0]

    def test_no_lora_kwargs_when_absent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        fake_pipeline = _FakeSDXLPipeline()
        loader = ModelLoader(pipeline_factory=lambda: fake_pipeline)
        inference = DiffusionInference(model_loader=loader)

        inference.colorize_panel("bluelock", "5", "1", 0, _bundle())

        assert "cross_attention_kwargs" not in fake_pipeline.calls[0]
        assert "ip_adapter_image" not in fake_pipeline.calls[0]


# ── PageAssembler (P4.9) ──────────────────────────────────────────────────────


class TestPageAssembler:
    """P4.9 — panel pasting, resize, text restoration, unsharp mask."""

    @staticmethod
    def _context(
        colorized_color: tuple[int, int, int] = (200, 150, 100),
        panel_size: int = 16,
        page_size: int = 32,
        text_detected: bool = False,
    ) -> InferenceContext:
        page = _solid_rgb((10, 10, 10), size=page_size)
        panel = PanelBoundingBox(
            panel_index=0, x1=0, y1=0, x2=panel_size, y2=panel_size, confidence=0.9
        )
        panel_state = PanelState(panel=panel)
        panel_state.colorized = _solid_rgb(colorized_color, size=panel_size)
        if text_detected:
            mask = np.zeros((panel_size, panel_size), dtype=np.uint8)
            mask[2:4, 2:4] = 255
            panel_state.text_mask = TextMaskResult(mask=mask, regions=[], text_detected=True)
        context = InferenceContext(
            anime_id="bluelock",
            chapter="5",
            page="1",
            page_image=page,
            style_vector=_style_vector(),
        )
        context.panels = [panel_state]
        return context

    def test_assemble_pastes_colorized_panel(self) -> None:
        context = self._context()
        assembler = PageAssembler(unsharp_amount=0.0)

        result = assembler.assemble(context)

        assert tuple(int(c) for c in result[5, 5]) == (200, 150, 100)

    def test_assemble_restores_text_region(self) -> None:
        context = self._context(text_detected=True)
        assembler = PageAssembler(unsharp_amount=0.0)

        result = assembler.assemble(context)

        assert tuple(int(c) for c in result[3, 3]) == (10, 10, 10)
        assert tuple(int(c) for c in result[10, 10]) == (200, 150, 100)

    def test_assemble_resizes_mismatched_panel(self) -> None:
        context = self._context()
        context.panels[0].colorized = _solid_rgb((50, 60, 70), size=8)
        assembler = PageAssembler(unsharp_amount=0.0)

        result = assembler.assemble(context)

        assert tuple(int(c) for c in result[5, 5]) == (50, 60, 70)

    def test_unsharp_mask_changes_output(self) -> None:
        context = self._context()

        sharp = PageAssembler(unsharp_amount=2.0, unsharp_sigma=3.0).assemble(context)
        flat = PageAssembler(unsharp_amount=0.0).assemble(context)

        assert not np.array_equal(sharp, flat)

    def test_missing_colorized_raises_inference_error(self) -> None:
        context = self._context()
        context.panels[0].colorized = None

        with pytest.raises(InferenceError):
            PageAssembler().assemble(context)

    def test_empty_panels_raises_validation_error(self) -> None:
        context = self._context()
        context.panels = []

        with pytest.raises(ValidationError):
            PageAssembler().assemble(context)


# ── ImageEncoder (P4.10) ──────────────────────────────────────────────────────


class TestImageEncoder:
    """P4.10 — WebP round-trip, quality affects size, target-range flag."""

    def test_encode_produces_valid_webp(self) -> None:
        encoder = ImageEncoder()
        image = _solid_rgb((100, 150, 200), size=64)

        encoded = encoder.encode(image)

        assert encoded.data[:4] == b"RIFF"
        assert encoded.data[8:12] == b"WEBP"
        decoded = Image.open(io.BytesIO(encoded.data))
        assert decoded.size == (64, 64)

    def test_quality_affects_size_on_noisy_input(self) -> None:
        rng = np.random.default_rng(42)
        noisy = rng.integers(0, 256, (256, 256, 3), dtype=np.uint8)

        low = ImageEncoder(quality=5).encode(noisy)
        high = ImageEncoder(quality=95).encode(noisy)

        assert low.size_bytes < high.size_bytes

    def test_rejects_non_uint8(self) -> None:
        encoder = ImageEncoder()
        with pytest.raises(ValidationError):
            encoder.encode(np.zeros((8, 8, 3), dtype=np.float32))

    def test_rejects_wrong_shape(self) -> None:
        encoder = ImageEncoder()
        with pytest.raises(ValidationError):
            encoder.encode(np.zeros((8, 8), dtype=np.uint8))

    def test_tiny_image_flagged_out_of_target_range(self) -> None:
        encoder = ImageEncoder(target_min_kb=200, target_max_kb=400)
        image = _solid_rgb((0, 0, 0), size=8)

        encoded = encoder.encode(image)

        assert encoded.in_target_range is False


# ── MangaDexClient (P4.11) ────────────────────────────────────────────────────


class TestMangaDexClient:
    """P4.11 — @Home resolution + page fetch via httpx.MockTransport, rate limiting."""

    @staticmethod
    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/at-home/server/" in url:
            return httpx.Response(
                200,
                json={
                    "baseUrl": "https://cdn.example",
                    "chapter": {
                        "hash": "abc123",
                        "data": ["1.png", "2.png"],
                        "dataSaver": ["1.jpg"],
                    },
                },
            )
        if url == "https://cdn.example/data/abc123/1.png":
            return httpx.Response(
                200, content=b"fake-page-bytes", headers={"content-type": "image/png"}
            )
        return httpx.Response(404)

    @pytest.mark.asyncio
    async def test_fetch_page_full_flow(self) -> None:
        transport = httpx.MockTransport(self._handler)
        async with MangaDexClient(transport=transport) as client:
            server = await client.get_at_home_server("chapter-1")
            assert server.page_count == 2

            page = await client.fetch_page("chapter-1", 0)
            assert page.content == b"fake-page-bytes"
            assert page.content_type == "image/png"
            assert page.data_saver is False

    @pytest.mark.asyncio
    async def test_fetch_page_out_of_range_raises(self) -> None:
        transport = httpx.MockTransport(self._handler)
        async with MangaDexClient(transport=transport) as client:
            with pytest.raises(ValidationError):
                await client.fetch_page("chapter-1", 5)

    @pytest.mark.asyncio
    async def test_at_home_server_error_raises_external_api_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(asyncio, "sleep", AsyncMock())  # skip real retry backoff delays

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500)

        transport = httpx.MockTransport(handler)
        async with MangaDexClient(transport=transport) as client:
            with pytest.raises(ExternalAPIError):
                await client.get_at_home_server("chapter-1")

    @pytest.mark.asyncio
    async def test_empty_chapter_id_rejected(self) -> None:
        async with MangaDexClient() as client:
            with pytest.raises(ValidationError):
                await client.get_at_home_server("")

    def test_rate_limiter_exhausts_quota(self) -> None:
        from src.utils.exceptions import RateLimitError

        limiter = _MinuteRateLimiter(limit_per_minute=2)
        limiter.check_and_increment()
        limiter.check_and_increment()
        with pytest.raises(RateLimitError):
            limiter.check_and_increment()


# ── Partial failure recovery (P4.12) ─────────────────────────────────────────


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
    def apply(self, image: Any) -> Any:
        from src.services.screentone_filter import ScreentoneFilterResult

        return ScreentoneFilterResult(filtered=image, screentone_detected=False, energy_ratio=0.0)


class TestPartialFailureRecovery:
    """P4.12 — per-panel retry then B&W fallback (max 3 retries, PRD F-2.11)."""

    @staticmethod
    def _pipeline(diffusion_fn: Any, max_panel_retries: int = 3) -> InferencePipeline:
        panels = [PanelBoundingBox(panel_index=0, x1=0, y1=0, x2=16, y2=16, confidence=0.9)]
        return InferencePipeline(
            panel_detector=_FakePanelDetector(panels),
            text_protector=_FakeTextProtector(),
            screentone_filter=_FakeScreentoneFilter(),
            conditioner=ConditioningMerger(),
            diffusion_fn=diffusion_fn,
            post_process_fn=lambda ctx: ctx.page_image,
            max_panel_retries=max_panel_retries,
        )

    @staticmethod
    def _context() -> InferenceContext:
        return InferenceContext(
            anime_id="bluelock",
            chapter="5",
            page="1",
            page_image=_solid_rgb((5, 5, 5), size=32),
            style_vector=_style_vector(),
        )

    def test_always_failing_diffusion_falls_back_to_bw(self) -> None:
        call_count = 0

        def failing_diffusion_fn(panel_state: PanelState, ctx: InferenceContext) -> np.ndarray:
            nonlocal call_count
            call_count += 1
            raise RuntimeError("GPU exploded")

        pipeline = self._pipeline(failing_diffusion_fn, max_panel_retries=3)
        context = self._context()

        result = pipeline.run(context)

        assert call_count == 3
        assert result.state is PipelineState.COMPLETED
        assert result.panels[0].fallback_used is True
        expected_bw = context.page_image[0:16, 0:16]
        assert np.array_equal(result.panels[0].colorized, expected_bw)

    def test_succeeds_before_exhausting_retries(self) -> None:
        attempts = 0

        def flaky_diffusion_fn(panel_state: PanelState, ctx: InferenceContext) -> np.ndarray:
            nonlocal attempts
            attempts += 1
            if attempts < 2:
                raise RuntimeError("transient GPU error")
            return np.full((16, 16, 3), 222, dtype=np.uint8)

        pipeline = self._pipeline(flaky_diffusion_fn, max_panel_retries=3)
        context = self._context()

        result = pipeline.run(context)

        assert attempts == 2
        assert result.panels[0].fallback_used is False
        assert (result.panels[0].colorized == 222).all()


class TestGPUOOMStress:
    """Phase 10 P10.3 — GPU OOM stress test.

    TestDiffusionInference above proves DiffusionInference's own reduced-step
    retry in isolation; TestPartialFailureRecovery above proves
    InferencePipeline's per-panel retry+B&W-fallback using a fake
    diffusion_fn that raises a plain RuntimeError directly. Neither proves
    the two wired together for real: DiffusionInference's internal OOM
    retry exhausting (raising GPUError) *as seen by* InferencePipeline's
    outer per-panel retry loop, under enough volume to call it a stress
    test rather than a single incident. That's what this covers — the
    full Architecture.md #4 fail-open chain (OOM -> reduced steps ->
    GPUError -> per-panel retry -> B&W passthrough), proving no page ever
    hard-fails no matter how persistently the GPU OOMs.
    """

    @staticmethod
    def _always_oom_diffusion_fn() -> Any:
        loader = ModelLoader(pipeline_factory=lambda: _FakeSDXLPipeline(oom_first_n=999_999))
        diffusion = DiffusionInference(model_loader=loader)

        def _fn(panel_state: PanelState, context: InferenceContext) -> np.ndarray:
            assert panel_state.conditioning is not None
            result = diffusion.colorize_panel(
                context.anime_id,
                context.chapter,
                context.page,
                panel_state.panel.panel_index,
                panel_state.conditioning,
            )
            return result.image

        return _fn

    def test_persistent_oom_never_crashes_and_always_completes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monkeypatch.setattr(torch.cuda, "empty_cache", lambda: None)

        panels = [
            PanelBoundingBox(panel_index=i, x1=0, y1=0, x2=16, y2=16, confidence=0.9)
            for i in range(3)
        ]
        pipeline = InferencePipeline(
            panel_detector=_FakePanelDetector(panels),
            text_protector=_FakeTextProtector(),
            screentone_filter=_FakeScreentoneFilter(),
            conditioner=ConditioningMerger(),
            diffusion_fn=self._always_oom_diffusion_fn(),
            post_process_fn=lambda ctx: ctx.page_image,
            max_panel_retries=3,
        )

        for page_num in range(20):
            context = InferenceContext(
                anime_id="stress-test",
                chapter="1",
                page=str(page_num),
                page_image=_solid_rgb((page_num % 255, 10, 10), size=32),
                style_vector=_style_vector(),
            )

            result = pipeline.run(context)

            assert result.state is PipelineState.COMPLETED
            assert all(p.fallback_used for p in result.panels)
            expected_bw = context.page_image[0:16, 0:16]
            for panel in result.panels:
                assert np.array_equal(panel.colorized, expected_bw)


# ── Audit logging (P4.13) ────────────────────────────────────────────────────


class TestInferenceAudit:
    """P4.13 — log_inference_result audit_logs row shape."""

    @staticmethod
    def _finished_context(
        state: PipelineState, error: str | None = None, fallback_count: int = 0
    ) -> InferenceContext:
        context = InferenceContext(
            anime_id="bluelock",
            chapter="5",
            page="1",
            page_image=_solid_rgb((1, 1, 1)),
            style_vector=_style_vector(),
        )
        context.state = state
        context.error = error
        panel = PanelBoundingBox(panel_index=0, x1=0, y1=0, x2=8, y2=8, confidence=0.9)
        context.panels = [
            PanelState(panel=panel, fallback_used=(i < fallback_count)) for i in range(2)
        ]
        return context

    @pytest.mark.asyncio
    async def test_logs_completed_event(self) -> None:
        session = MagicMock()
        context = self._finished_context(PipelineState.COMPLETED)

        entry = await log_inference_result(session, context, celery_task_id="task-1")

        session.add.assert_called_once()
        assert entry.event_type == "inference.completed"
        assert entry.payload["celery_task_id"] == "task-1"
        assert entry.payload["panel_count"] == 2

    @pytest.mark.asyncio
    async def test_logs_failed_event_with_error(self) -> None:
        session = MagicMock()
        context = self._finished_context(PipelineState.FAILED, error="boom")

        entry = await log_inference_result(session, context)

        assert entry.event_type == "inference.failed"
        assert entry.payload["error"] == "boom"

    @pytest.mark.asyncio
    async def test_tracks_fallback_panel_count(self) -> None:
        session = MagicMock()
        context = self._finished_context(PipelineState.COMPLETED, fallback_count=1)

        entry = await log_inference_result(session, context)

        assert entry.payload["fallback_panels"] == 1

    @pytest.mark.asyncio
    async def test_rejects_unfinished_pipeline(self) -> None:
        session = MagicMock()
        context = self._finished_context(PipelineState.INFERENCE)

        with pytest.raises(ValueError):
            await log_inference_result(session, context)


# ── Full pipeline on one page (P4.14 headline deliverable) ──────────────────


class _FakeYOLOBoxes:
    def __init__(self, xyxy: list[list[float]], conf: list[float]) -> None:
        self.xyxy = xyxy
        self.conf = conf


class _FakeYOLOResult:
    def __init__(self, boxes: _FakeYOLOBoxes) -> None:
        self.boxes = boxes


class _FakeYOLOModel:
    def __init__(self, results: list[_FakeYOLOResult]) -> None:
        self._results = results

    def predict(
        self, image: Any, conf: float = 0.25, verbose: bool = False
    ) -> list[_FakeYOLOResult]:
        return self._results

    def to(self, device: str) -> _FakeYOLOModel:
        return self


class TestFullPipelineOnOnePage:
    """P4.14 — every P4.1-P4.10 stage wired for real end-to-end on one page.

    Only the SDXL/YOLO model *constructors* are faked (via ModelLoader's
    injected factories) to avoid multi-GB downloads; every stage's own
    logic (panel box extraction, OCR mask building, screentone detection,
    conditioning, deterministic seeding, page assembly, unsharp masking,
    WebP encoding) runs for real.
    """

    def test_end_to_end_produces_valid_webp(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)

        page = _solid_rgb((30, 30, 30), size=32)
        yolo_boxes = _FakeYOLOBoxes(xyxy=[[0, 0, 16, 16]], conf=[0.95])
        panel_detector = PanelDetector(model=_FakeYOLOModel([_FakeYOLOResult(yolo_boxes)]))

        text_protector = TextProtector()
        no_text_data = {
            "text": [""],
            "conf": [-1],
            "left": [0],
            "top": [0],
            "width": [0],
            "height": [0],
        }
        monkeypatch.setattr(text_protector, "_run_ocr", lambda image: no_text_data)

        diffusion_loader = ModelLoader(pipeline_factory=lambda: _FakeSDXLPipeline())
        diffusion = DiffusionInference(model_loader=diffusion_loader)

        def diffusion_fn(panel_state: PanelState, ctx: InferenceContext) -> np.ndarray:
            assert panel_state.conditioning is not None
            result = diffusion.colorize_panel(
                ctx.anime_id,
                ctx.chapter,
                ctx.page,
                panel_state.panel.panel_index,
                panel_state.conditioning,
            )
            return result.image

        assembler = PageAssembler()

        pipeline = InferencePipeline(
            panel_detector=panel_detector,
            text_protector=text_protector,
            screentone_filter=ScreentoneFilter(),
            conditioner=ConditioningMerger(),
            diffusion_fn=diffusion_fn,
            post_process_fn=assembler.assemble,
        )
        context = InferenceContext(
            anime_id="bluelock",
            chapter="5",
            page="1",
            page_image=page,
            style_vector=_style_vector(),
        )

        result = pipeline.run(context)

        assert result.state is PipelineState.COMPLETED
        assert result.final_page is not None
        assert result.final_page.shape == page.shape
        assert result.panels[0].fallback_used is False

        encoded = ImageEncoder().encode(result.final_page)
        assert encoded.data[:4] == b"RIFF"
        assert encoded.data[8:12] == b"WEBP"
