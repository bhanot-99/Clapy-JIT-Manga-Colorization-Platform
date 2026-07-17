"""FastAPI application factory.

Phase 0: hello-world app with health probe.
Phase 1: lifespan, CORS, request-id middleware, global error handler.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI

from src import __version__
from src.config.logging import get_logger, setup_logging
from src.config.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan. Phase 1 will add DB/Redis/Celery boot."""
    settings = get_settings()
    setup_logging(settings.log_level)
    log = get_logger("clapy.startup")
    log.info(
        "application_startup",
        app=settings.app_name,
        env=settings.app_env,
        version=__version__,
    )
    yield
    log.info("application_shutdown", app=settings.app_name)


def create_app() -> FastAPI:
    """Application factory."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.app_env != "prod" else None,
        redoc_url="/redoc" if settings.app_env != "prod" else None,
    )

    @app.get("/", tags=["meta"])
    async def root() -> dict:
        """Root endpoint — sanity probe."""
        return {
            "service": settings.app_name,
            "version": __version__,
            "env": settings.app_env,
            "status": "operational",
        }

    @app.get("/health/live", tags=["health"])
    async def liveness() -> dict:
        """Liveness probe — process is up."""
        return {
            "status": "alive",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app


app = create_app()
