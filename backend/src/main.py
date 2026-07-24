"""FastAPI application factory.

Phase 0: hello-world app with health probe.
Phase 1: lifespan DB/Redis boot, CORS, RequestID middleware,
         global error handler, health router.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from starlette.exceptions import HTTPException as StarletteHTTPException

from src import __version__
from src.config.logging import get_logger, setup_logging
from src.config.settings import get_settings
from src.config.tracing import setup_tracing
from src.middleware.error_handler import (
    UnhandledExceptionMiddleware,
    http_exception_handler,
    neural_palette_exception_handler,
    validation_exception_handler,
)
from src.middleware.rate_limit import install_rate_limiting, limiter
from src.middleware.request_id import RequestIDMiddleware
from src.middleware.security_headers import SecurityHeadersMiddleware
from src.utils.exceptions import NeuralPaletteError

# Configure logging immediately at import time so that any log emitted
# before the lifespan runs (e.g. middleware) uses structured JSON output.
# setup_logging() is idempotent — the lifespan calling it again is a no-op.
_settings = get_settings()
setup_logging(_settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — startup and shutdown hooks.

    Startup order:
      1. Logging configured (idempotent, already done at import time).
      2. Database pool created + connectivity verified.
      3. Redis pool created + PING verified.

    Shutdown order (reverse):
      1. Redis pool closed.
      2. Database pool closed.
    """
    settings = get_settings()
    setup_logging(settings.log_level)  # idempotent
    log = get_logger("clapy.startup")

    log.info(
        "application_startup",
        app=settings.app_name,
        env=settings.app_env,
        version=__version__,
    )

    # ── Database ──────────────────────────────────────────────────────────
    from src.config.database import close_db, init_db

    await init_db()
    log.info("database_ready")

    # ── Redis ─────────────────────────────────────────────────────────────
    from src.config.redis import close_redis, init_redis

    await init_redis()
    log.info("redis_ready")

    # ── WebSocket Redis bridge (P8 prerequisite) ────────────────────────────
    # Forwards colorize_page's cross-process Pub/Sub pushes to this
    # process's locally-connected reader sockets — see
    # src/websocket/redis_bridge.py's module docstring.
    from src.websocket.redis_bridge import redis_ws_bridge

    await redis_ws_bridge.start()
    log.info("redis_ws_bridge_ready")

    yield  # ── application is running ─────────────────────────────────────

    # ── Shutdown ──────────────────────────────────────────────────────────
    await redis_ws_bridge.stop()
    log.info("redis_ws_bridge_closed")

    await close_redis()
    log.info("redis_closed")

    await close_db()
    log.info("database_closed")

    log.info("application_shutdown", app=settings.app_name)


def create_app() -> FastAPI:
    """Application factory.

    Returns:
        Fully configured FastAPI instance.
    """
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_prod else None,
        redoc_url="/redoc" if not settings.is_prod else None,
    )

    # ── Middleware (outermost → innermost) ────────────────────────────────
    # Note: Starlette applies middleware in reverse-registration order.
    # Add UnhandledExceptionMiddleware first so it wraps everything.

    app.add_middleware(UnhandledExceptionMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    install_rate_limiting(app)

    # ── Exception handlers ────────────────────────────────────────────────
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(NeuralPaletteError, neural_palette_exception_handler)  # type: ignore[arg-type]

    # ── Routers ───────────────────────────────────────────────────────────
    from src.routers.admin import router as admin_router
    from src.routers.auth import router as auth_router
    from src.routers.catalog import router as catalog_router
    from src.routers.health import router as health_router
    from src.routers.library import router as library_router
    from src.routers.reader import router as reader_router
    from src.routers.websocket import router as websocket_router

    app.include_router(health_router)
    app.include_router(websocket_router)
    app.include_router(admin_router)
    app.include_router(auth_router)
    app.include_router(catalog_router)
    app.include_router(reader_router)
    app.include_router(library_router)

    # ── Observability ─────────────────────────────────────────────────────
    # Exposes every Prometheus metric registered in this process's registry
    # (gpu_monitor.py's gauges, utils/metrics.py's counters/histogram/gauge)
    # — scraped per infra/monitoring/prometheus.yml's "clapy-backend" job
    # (P6.7). Celery workers run as separate processes and expose their own
    # metrics via a dedicated port (src/config/celery.py's
    # worker_process_init hook), scraped by that same file's
    # "clapy-celery-worker" job.
    app.mount("/metrics", make_asgi_app())

    # Opt-in (settings.enable_distributed_tracing, default False) — no-op
    # in every environment until explicitly turned on.
    setup_tracing(app)

    # ── Root probe ────────────────────────────────────────────────────────
    @app.get("/", tags=["meta"], summary="Root sanity probe")
    async def root() -> dict:
        """Root endpoint — sanity probe.

        Returns:
            Service metadata dict.
        """
        return {
            "service": settings.app_name,
            "version": __version__,
            "env": settings.app_env,
            "status": "operational",
        }

    # ── Legacy liveness (keep for backward compat with P0 tests) ─────────
    # MUST also be @limiter.exempt: slowapi's SlowAPIMiddleware resolves the
    # "current route" for exemption checks by scanning *every* registered
    # route that matches the request path and keeping the LAST match (see
    # `_find_route_handler` in slowapi/middleware.py) -- it does not stop at
    # the first match the way Starlette's own dispatcher does. Since this
    # duplicate route is registered after health_router's exempt `/live`,
    # slowapi was checking exemption against *this* function, not the one
    # actually serving the request -- live-verified against a real running
    # server (Session 21): /health/live was silently getting rate-limited
    # despite health.py's route being decorated, until this was added too.
    @app.get(
        "/health/live",
        tags=["health"],
        summary="Liveness probe (legacy path)",
        include_in_schema=False,  # canonical path is /health/live via router
    )
    @limiter.exempt  # type: ignore[untyped-decorator]  # slowapi's decorator ships no type stubs
    async def liveness_legacy() -> dict:
        """Legacy liveness probe — kept for P0 test backward compatibility.

        Returns:
            JSON with status=alive and current UTC timestamp.
        """
        return {
            "status": "alive",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app


app = create_app()
