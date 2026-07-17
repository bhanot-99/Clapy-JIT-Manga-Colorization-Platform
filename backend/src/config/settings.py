"""Application settings — env-driven via pydantic-settings.

All env vars are enumerated in /.env.example.
Loaded once at startup via get_settings() which is LRU-cached.

Phase 0: App + Server block.
Phase 1: Database, Redis, Security blocks added.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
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
    database_pool_size: int = Field(default=20, ge=1)
    database_max_overflow: int = Field(default=40, ge=0)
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

    # ── External APIs (Phase 2+) ──────────────────────────────────────
    mangadex_base_url: str = Field(default="https://api.mangadex.org")
    mangadex_rate_limit_per_min: int = Field(default=60)
    consumet_base_url: str = Field(default="https://api.consumet.org")
    consumet_rate_limit_per_day: int = Field(default=5)

    # ── GPU / ML (Phase 4+) ───────────────────────────────────────────
    cuda_visible_devices: str = Field(default="0")
    gpu_memory_limit_gb: int = Field(default=16, ge=4)
    enable_gpu_monitoring: bool = Field(default=True)
    enable_dna_extraction_cron: bool = Field(default=True)
    dna_extraction_daily_quota: int = Field(default=5, ge=1)

    # ── Inference (Phase 4+) ──────────────────────────────────────────
    sdxl_model_name: str = Field(default="stabilityai/stable-diffusion-xl-base-1.0")
    controlnet_model_name: str = Field(default="lllyasviel/sd-controlnet-lineart")
    yolo_model_name: str = Field(default="yolov8m.pt")
    inference_default_steps: int = Field(default=30, ge=1)
    inference_guidance_scale: float = Field(default=7.5, ge=1.0)
    inference_oom_retry_steps: int = Field(default=15, ge=1)

    # ── Caching (Phase 6) ─────────────────────────────────────────────
    color_cache_ttl_seconds: int = Field(default=604800)  # 7 days
    bw_proxy_ttl_seconds: int = Field(default=2592000)  # 30 days

    # ── Object Storage (Phase 3+) ─────────────────────────────────────
    s3_bucket: str = Field(default="neural-palette-dna")
    s3_region: str = Field(default="us-east-1")
    s3_lora_prefix: str = Field(default="lora")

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings singleton.

    Call get_settings.cache_clear() in tests that need a fresh instance.
    """
    return Settings()
