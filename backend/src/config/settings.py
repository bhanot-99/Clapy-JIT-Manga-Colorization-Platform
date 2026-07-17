"""Application settings, env-driven via pydantic-settings.

All env vars are listed in /media/bhanot/Main_Storage/Development/CLAPY/.env.example.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Root settings, loaded from env + .env file.

    Phase 1 will extend this with database/redis/celery/security blocks.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_env: str = Field(default="local", description="local | staging | prod")
    app_name: str = Field(default="Neural Palette API")
    log_level: str = Field(default="INFO", description="DEBUG | INFO | WARNING | ERROR | CRITICAL")
    enable_distributed_tracing: bool = Field(default=False)

    # Server
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        description="Allowed CORS origins. Never use ['*'] in non-dev.",
    )

    # Version
    version: str = "0.1.0"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
