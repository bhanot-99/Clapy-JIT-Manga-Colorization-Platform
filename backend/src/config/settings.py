"""Application settings — env-driven via pydantic-settings.

All env vars are enumerated in /.env.example.
Loaded once at startup via get_settings() which is LRU-cached.

Phase 0: App + Server block.
Phase 1: Database, Redis, Security blocks added.
"""

from __future__ import annotations

from functools import lru_cache
from typing import ClassVar

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Root settings object.

    Values are loaded from environment variables (case-insensitive).
    An optional .env file at the project root is also read.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ───────────────────────────────────────────────────────────
    app_env: str = Field(default="local", description="local | staging | prod")
    app_name: str = Field(default="Neural Palette API")
    log_level: str = Field(
        default="INFO",
        description="DEBUG | INFO | WARNING | ERROR | CRITICAL",
    )
    enable_distributed_tracing: bool = Field(default=False)
    version: str = Field(default="0.1.0")

    # ── Server ────────────────────────────────────────────────────────
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        description="Allowed CORS origins. Never use ['*'] in non-dev.",
    )

    # ── Database (Phase 1) ────────────────────────────────────────────
    database_url: str = Field(
        default="postgresql://neural_palette:secure_password_dev@localhost:5432/neural_palette_dev",
        description="Sync SQLAlchemy URL for Alembic migrations.",
    )
    database_url_async: str = Field(
        default="postgresql+asyncpg://neural_palette:secure_password_dev@localhost:5432/neural_palette_dev",
        description="Async SQLAlchemy URL for the FastAPI app.",
    )
    # Every OS process that imports this settings class gets its own engine
    # + pool (the FastAPI backend, plus each Celery prefork worker child) —
    # 20+40=60/process was sized as if only one process existed. Phase 10
    # P10.2's load test found that under real concurrent load, backend +
    # Celery's forked children together could theoretically demand up to
    # ~180 connections against Postgres's then-default max_connections=100,
    # and Postgres does not gracefully shed load past that ceiling — it
    # refuses *all* new connections, including unrelated ones, and doesn't
    # self-recover once the pool has grown that large. 10+10=20/process
    # keeps several processes' worth comfortably under the now-raised
    # max_connections=200 (infra/docker-compose.yml).
    database_pool_size: int = Field(default=10, ge=1)
    database_max_overflow: int = Field(default=10, ge=0)
    database_pool_recycle: int = Field(default=3600, ge=60)
    database_pool_pre_ping: bool = Field(default=True)

    # ── Redis (Phase 1) ───────────────────────────────────────────────
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis URL for the cache layer.",
    )
    redis_max_connections: int = Field(default=50, ge=1)

    # ── Celery (Phase 5) ──────────────────────────────────────────────
    celery_broker_url: str = Field(default="redis://localhost:6379/1")
    celery_result_backend: str = Field(default="redis://localhost:6379/2")
    celery_task_time_limit: int = Field(default=43200)  # 12 h
    celery_task_soft_time_limit: int = Field(default=40000)  # ~11 h

    # ── Celery per-queue concurrency (Phase 5.8) ────────────────────────
    # Celery has no single-process "N workers per queue" knob — these are
    # the canonical values a dedicated worker process per queue should be
    # started with (`celery worker -Q <queue> --concurrency=<value>`), per
    # Architecture.md §7's 70%/30% GPU split. See `make dev-worker-*`.
    celery_high_queue_concurrency: int = Field(default=4, ge=1)
    celery_low_queue_concurrency: int = Field(default=2, ge=1)
    celery_extraction_queue_concurrency: int = Field(default=1, ge=1)

    # ── Security (Phase 1) ────────────────────────────────────────────
    jwt_secret: str = Field(
        default="change_me_in_production",
        description="MUST be overridden in staging/prod.",
    )
    jwt_algorithm: str = Field(default="HS256")
    jwt_expiry_minutes: int = Field(default=60, ge=1)
    api_key: str = Field(
        default="change_me_in_production",
        description="Static API key for service-to-service calls.",
    )

    # ── Google OAuth (Phase 9) ─────────────────────────────────────────
    google_client_id: str = Field(
        default="",
        description="Google Cloud OAuth 2.0 web client ID (F-5.12). Empty in local dev "
        "until a real Google Cloud client is created.",
    )
    google_client_secret: str = Field(default="")
    google_redirect_uri: str = Field(
        default="http://localhost:8000/auth/google/callback",
        description="Must exactly match an Authorized redirect URI on the Google client.",
    )
    frontend_base_url: str = Field(
        default="http://localhost:3000",
        description="Where /auth/google/callback redirects back to after minting a token.",
    )
    oauth_state_ttl_seconds: int = Field(
        default=600,
        ge=60,
        description="How long a PKCE code_verifier/state pair survives in Redis before "
        "the OAuth round-trip must complete.",
    )

    # ── External APIs (Phase 2+) ──────────────────────────────────────
    mangadex_base_url: str = Field(default="https://api.mangadex.org")
    mangadex_rate_limit_per_min: int = Field(default=60)
    # consumet_base_url / consumet_rate_limit_per_day removed in P11.3 along
    # with consumet_client.py — Consumet aggregates pirated anime streams and
    # is not a source this project uses. Anime frames come from local files the
    # user holds legitimately (LocalFileStrategy).

    # ── GPU / ML (Phase 4+) ───────────────────────────────────────────
    cuda_visible_devices: str = Field(default="0")
    gpu_memory_limit_gb: int = Field(default=16, ge=4)
    enable_gpu_monitoring: bool = Field(default=True)
    enable_dna_extraction_cron: bool = Field(default=True)
    dna_extraction_daily_quota: int = Field(default=5, ge=1)
    dna_n_clusters: int = Field(
        default=16,
        ge=1,
        description="Dominant-color clusters per series palette. Raised from 8 "
        "to 16 in P12.4: on real Chainsaw Man footage, k=8 allocated every "
        "cluster by screen area, so neutral backgrounds crowded out the "
        "saturated identity colors (no blue and no blonde appeared at all). "
        "k=16 recovers them while still matching the source by eye.",
    )
    dna_manifest_dir: str = Field(
        default="./data/dna_manifests",
        description="Root directory containing one BatchCollector manifest.json "
        "per anime, named <dna_manifest_dir>/<anime_id>/manifest.json. Populated "
        "by the ingestion pipeline; read by the daily extraction dispatch cron.",
    )

    # ── Inference (Phase 4+) ──────────────────────────────────────────
    sdxl_model_name: str = Field(default="stabilityai/stable-diffusion-xl-base-1.0")
    controlnet_model_name: str = Field(
        default="xinsir/controlnet-scribble-sdxl-1.0",
        description="ControlNet paired with sdxl_model_name in "
        "StableDiffusionXLControlNetPipeline, so it MUST be an SDXL "
        "ControlNet (cross_attention_dim 2048, addition_embed_type "
        "'text_time'); an SD1.5 one is 768-dim and cannot load. Fixed in "
        "P13.3 — the previous default 'lllyasviel/sd-controlnet-lineart' "
        "was doubly wrong: that repo has never existed (the sd-controlnet-* "
        "series has canny/scribble/etc but no lineart; lineart arrived in "
        "ControlNet 1.1 as control_v11p_sd15_lineart), and even the real "
        "SD1.5 lineart model is 768-dim. Chosen over TheMistoAI/MistoLine "
        "— also SDXL and arguably better on line art — because MistoLine "
        "ships only diffusion_pytorch_model.fp16.safetensors and so needs "
        "variant='fp16' passed at load; this one uses the standard layout "
        "and loads with no code change. Revisit after P13.8's quality "
        "verdict.",
    )
    yolo_model_name: str = Field(default="yolov8m.pt")
    inference_default_steps: int = Field(default=30, ge=1)
    inference_guidance_scale: float = Field(default=7.5, ge=1.0)
    inference_oom_retry_steps: int = Field(default=15, ge=1)
    inference_negative_prompt: str = Field(
        default="monochrome, grayscale, black and white, sketch, blurry, low quality, distorted",
    )
    inference_max_panel_retries: int = Field(
        default=3,
        ge=1,
        description="Max diffusion attempts per panel before falling back to "
        "the original B&W crop (PRD F-2.11).",
    )

    # ── Page Assembly (P4.9) ────────────────────────────────────────────
    page_assembly_unsharp_amount: float = Field(default=1.0, ge=0.0)
    page_assembly_unsharp_sigma: float = Field(default=2.0, gt=0.0)

    # ── Image Encoding (P4.10) ───────────────────────────────────────────
    webp_quality: int = Field(default=85, ge=0, le=100)
    webp_method: int = Field(default=6, ge=0, le=6)
    webp_target_min_kb: int = Field(default=200, ge=1)
    webp_target_max_kb: int = Field(default=400, ge=1)

    # ── GPU Monitor (P4.2) ─────────────────────────────────────────────
    gpu_memory_warning_threshold: float = Field(default=0.85, gt=0.0, le=1.0)
    gpu_memory_critical_threshold: float = Field(default=0.95, gt=0.0, le=1.0)

    # ── Panel Detection (P4.4) ─────────────────────────────────────────
    panel_detection_confidence_threshold: float = Field(default=0.25, ge=0.0, le=1.0)

    # ── Text Protection (P4.5) ─────────────────────────────────────────
    text_detection_min_confidence: float = Field(
        default=60.0,
        ge=0.0,
        le=100.0,
        description="Tesseract per-word confidence (0-100 scale) below which a "
        "detected text region is discarded as noise.",
    )
    text_mask_dilation_px: int = Field(default=5, ge=0)

    # ── Screentone Filter (P4.6) ────────────────────────────────────────
    screentone_high_pass_cutoff_ratio: float = Field(
        default=0.15,
        gt=0.0,
        lt=1.0,
        description="Fraction of min(height, width) used as the FFT low-pass "
        "radius; frequencies outside it are treated as screentone texture.",
    )
    screentone_gaussian_ksize: int = Field(
        default=5,
        ge=1,
        description="Gaussian blur kernel size (must be odd) applied after the "
        "FFT low-pass step to smooth residual ringing artifacts.",
    )
    screentone_detection_threshold: float = Field(
        default=0.35,
        gt=0.0,
        lt=1.0,
        description="High-frequency energy ratio above which an image is "
        "classified as screentoned and the defog filter is applied.",
    )

    # ── Conditioning (P4.7) ──────────────────────────────────────────────
    controlnet_conditioning_scale: float = Field(default=1.0, ge=0.0, le=2.0)
    inference_lora_scale: float = Field(default=0.8, ge=0.0, le=2.0)
    ip_adapter_model_name: str = Field(default="h94/IP-Adapter")
    ip_adapter_scale: float = Field(default=0.6, ge=0.0, le=2.0)

    # ── LoRA Training (Phase 3.6) ──────────────────────────────────────
    lora_rank: int = Field(default=16, ge=1)
    lora_alpha: int = Field(default=32, ge=1)
    lora_learning_rate: float = Field(default=1e-4, gt=0)
    lora_train_steps: int = Field(default=500, ge=1)
    lora_train_batch_size: int = Field(default=1, ge=1)
    lora_output_dir: str = Field(default="./lora_output")

    # ── Caching (Phase 6) ─────────────────────────────────────────────
    color_cache_ttl_seconds: int = Field(default=604800)  # 7 days
    bw_proxy_ttl_seconds: int = Field(default=2592000)  # 30 days

    # ── Experimental: streaming delivery (branch experiment/backend) ───
    # Step A of streaming_technique.md Steps 2-7. Not part of the committed
    # P0-P10 architecture; see src/utils/signed_url.py.
    enable_signed_image_urls: bool = Field(
        default=True,
        description="Mint HMAC-signed, expiring page-image URLs in the chapter "
        "manifest so a native <img src> can load page bytes without an "
        "Authorization header. When False, the manifest emits unsigned URLs and "
        "the bytes route falls back to header auth — the pre-experiment "
        "behaviour, kept switchable so both paths can be benchmarked against "
        "one running backend.",
    )
    signed_url_ttl_seconds: int = Field(
        default=3600,
        ge=60,
        description="Lifetime of a signed image URL. Bounds the exposure of what "
        "is deliberately a non-user-bound bearer capability (see signed_url.py) — "
        "long enough to outlive a reading session's page loads, short enough that "
        "a leaked URL dies on its own.",
    )
    signed_url_secret: str | None = Field(
        default=None,
        description="Dedicated HMAC key for image URL signing. Falls back to "
        "jwt_secret when unset, so local dev needs no extra config; set it in "
        "prod to rotate image signing independently of session tokens.",
    )
    enable_image_cache_headers: bool = Field(
        default=True,
        description="Emit Cache-Control/ETag on page-image responses (Step B of "
        "streaming_technique.md Step 4). Safe because every image URL is "
        "content-addressed: B&W carries MangaDex's per-release chapter_id, and "
        "colorized carries the series' anime_dna.version, so re-extracted DNA "
        "produces a different URL rather than stale bytes at the same one. "
        "max-age is capped at the URL signature's own remaining life so a "
        "cached response can never outlive its authorization.",
    )
    enable_direct_cdn_urls: bool = Field(
        default=True,
        description="Include MangaDex @Home direct image URLs in the chapter "
        "manifest (Step C of streaming_technique.md Steps 3/4), letting the "
        "reader fetch B&W pages straight from the CDN node instead of "
        "streaming every byte through this origin. Our own proxy URL is still "
        "sent alongside as the fallback, since @Home URLs are short-lived. "
        "Costs one extra MangaDex /at-home/server call per chapter open.",
    )

    # ── Observability (Phase 6) ────────────────────────────────────────
    worker_metrics_port: int = Field(
        default=9808,
        description="Port each Celery worker process exposes its own Prometheus "
        "/metrics on. Workers are separate OS processes from the FastAPI app "
        "(which exposes its own /metrics via main.py), so gpu_memory_*/"
        "inference_duration_seconds (recorded worker-side) need their own "
        "scrape target — see infra/monitoring/prometheus.yml's "
        "clapy-celery-worker job.",
    )
    rate_limit_per_ip: str = Field(
        default="5/second",
        description="Global per-IP rate limit backstop (Architecture.md §10), "
        "slowapi limit-string format.",
    )
    rate_limit_per_user: str = Field(
        default="60/minute",
        description="Per-authenticated-user rate limit (Architecture.md §10 / "
        "P10.7), applied on top of rate_limit_per_ip on real content routes "
        "via src.middleware.rate_limit.user_or_ip_key. slowapi limit-string "
        "format.",
    )
    otel_service_name: str = Field(default="neural-palette-api")
    otel_exporter_otlp_endpoint: str | None = Field(
        default=None,
        description="OTLP collector endpoint (e.g. http://localhost:4317). If "
        "unset while enable_distributed_tracing=True, spans are printed to "
        "stdout via a console exporter instead — usable for local dev without "
        "standing up a real collector.",
    )

    # ── Lookahead (Phase 5.3/5.4) ──────────────────────────────────────
    lookahead_chapter_count: int = Field(
        default=5,
        ge=1,
        description="How many chapters ahead of the current one to "
        "auto-enqueue at low priority (PRD F-3.4, ch N+1 to N+5).",
    )

    # ── Object Storage (Phase 3+) ─────────────────────────────────────
    s3_bucket: str = Field(default="neural-palette-dna")
    s3_region: str = Field(default="us-east-1")
    s3_lora_prefix: str = Field(default="lora")
    s3_bw_proxy_prefix: str = Field(
        default="bw-proxy",
        description="S3 key prefix for the durable B&W page proxy store (PRD F-4.2). "
        "CloudFront sits in front of this bucket as CDN edge config, not app code.",
    )
    s3_access_key_id: str | None = Field(
        default=None,
        description="Explicit AWS access key. Falls back to boto3's default "
        "credential chain (env vars, IAM role, ~/.aws/credentials) if unset.",
    )
    s3_secret_access_key: str | None = Field(default=None)
    s3_endpoint_url: str | None = Field(
        default=None,
        description="Override for S3-compatible backends (e.g. Cloudflare R2). "
        "Leave unset to use real AWS S3.",
    )

    # ── Derived helpers ───────────────────────────────────────────────
    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def is_local(self) -> bool:
        return self.app_env == "local"

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {allowed}, got {v!r}")
        return upper

    @field_validator("app_env")
    @classmethod
    def _validate_app_env(cls, v: str) -> str:
        allowed = {"local", "staging", "prod"}
        if v not in allowed:
            raise ValueError(f"app_env must be one of {allowed}, got {v!r}")
        return v

    # Both jwt_secret and api_key ship a "change_me_in_production" default
    # so local dev works out of the box (F-1.1). This validator makes sure
    # that placeholder — or any other too-short secret — can never actually
    # reach staging/prod: it's a startup crash instead of a silently signed
    # JWT an attacker could forge offline.
    _MIN_SECRET_LENGTH: ClassVar[int] = 32

    @model_validator(mode="after")
    def _validate_secrets_outside_local(self) -> Settings:
        if self.is_local:
            return self
        for field_name in ("jwt_secret", "api_key"):
            value = getattr(self, field_name)
            if value == "change_me_in_production" or len(value) < self._MIN_SECRET_LENGTH:
                raise ValueError(
                    f"{field_name} must be set to a real secret of at least "
                    f"{self._MIN_SECRET_LENGTH} characters when app_env={self.app_env!r} "
                    "(the local-dev default is not allowed outside app_env=local)."
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings singleton.

    Call get_settings.cache_clear() in tests that need a fresh instance.
    """
    return Settings()
