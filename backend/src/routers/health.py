"""Health-check endpoints.

Phase 1 P1.9.
PRD ref: F-1.14.

Endpoints:
  GET /health/live   — Liveness probe: process is running (no external deps).
  GET /health/ready  — Readiness probe: DB + Redis are reachable.
  GET /health/full   — Full diagnostic: all subsystems with individual status.

Response shapes:

  /health/live → 200
  {
    "status": "alive",
    "timestamp": "2026-07-18T06:30:00+00:00"
  }

  /health/ready → 200 | 503
  {
    "status": "ready" | "not_ready",
    "checks": {
      "database": "ok" | "error: <msg>",
      "redis":    "ok" | "error: <msg>"
    }
  }

  /health/full → 200 | 503
  {
    "status": "healthy" | "degraded",
    "version": "0.1.0",
    "env": "local",
    "checks": {
      "database": "ok" | "error: <msg>",
      "redis":    "ok" | "error: <msg>"
    }
  }
"""

from __future__ import annotations

from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from src import __version__
from src.config.settings import get_settings
from src.middleware.rate_limit import limiter

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "/live",
    summary="Liveness probe",
    description=(
        "Returns 200 if the process is alive. "
        "Does not check external dependencies. "
        "Use for Kubernetes liveness probes."
    ),
    status_code=status.HTTP_200_OK,
)
@limiter.exempt  # type: ignore[untyped-decorator]  # slowapi's decorator ships no type stubs
async def liveness() -> dict:
    """Liveness probe — process is up.

    Returns:
        JSON with ``status=alive`` and current UTC timestamp.
    """
    return {
        "status": "alive",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get(
    "/ready",
    summary="Readiness probe",
    description=(
        "Returns 200 when the service can accept traffic (DB + Redis reachable). "
        "Returns 503 when any dependency is down. "
        "Use for Kubernetes readiness probes."
    ),
)
@limiter.exempt  # type: ignore[untyped-decorator]  # slowapi's decorator ships no type stubs
async def readiness() -> JSONResponse:
    """Readiness probe — checks database and Redis connectivity.

    Returns:
        200 JSONResponse with status=ready when all checks pass.
        503 JSONResponse with status=not_ready when any check fails.
    """
    checks = await _run_checks()
    all_ok = all(v == "ok" for v in checks.values())
    http_status = status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=http_status,
        content={
            "status": "ready" if all_ok else "not_ready",
            "checks": checks,
        },
    )


@router.get(
    "/full",
    summary="Full diagnostic health check",
    description=(
        "Returns detailed subsystem status including version, environment, "
        "and individual component health. "
        "Returns 200 when all checks pass, 503 when any check fails."
    ),
)
@limiter.exempt  # type: ignore[untyped-decorator]  # slowapi's decorator ships no type stubs
async def full_health() -> JSONResponse:
    """Full diagnostic health check.

    Returns:
        200 JSONResponse with status=healthy when all checks pass.
        503 JSONResponse with status=degraded when any check fails.
    """
    settings = get_settings()
    checks = await _run_checks()
    all_ok = all(v == "ok" for v in checks.values())
    http_status = status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=http_status,
        content={
            "status": "healthy" if all_ok else "degraded",
            "version": __version__,
            "env": settings.app_env,
            "checks": checks,
        },
    )


# ── Internal helpers ───────────────────────────────────────────────────────────


async def _run_checks() -> dict[str, str]:
    """Run all dependency checks concurrently.

    Returns:
        Dict mapping check name to ``"ok"`` or ``"error: <message>"``.
    """
    import asyncio

    db_status, redis_status = await asyncio.gather(
        _check_database(),
        _check_redis(),
        return_exceptions=False,
    )
    return {
        "database": db_status,
        "redis": redis_status,
    }


async def _check_database() -> str:
    """Ping the database with a simple SELECT 1.

    Returns:
        ``"ok"`` on success, ``"error: <message>"`` on failure.
    """
    try:
        from sqlalchemy import text

        from src.config.database import get_engine

        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # noqa: BLE001
        logger.warning("health_check_db_failed", error=str(exc))
        return f"error: {exc}"


async def _check_redis() -> str:
    """Ping Redis.

    Returns:
        ``"ok"`` on success, ``"error: <message>"`` on failure.
    """
    try:
        import redis.asyncio as aioredis

        from src.config.redis import get_redis_pool

        pool = get_redis_pool()
        client = aioredis.Redis(connection_pool=pool)
        try:
            pong = await client.ping()
            if not pong:
                return "error: PING returned falsy"
        finally:
            await client.aclose()
        return "ok"
    except RuntimeError:
        # Redis pool not yet initialised (e.g. during testing without Redis).
        return "error: pool not initialised"
    except Exception as exc:  # noqa: BLE001
        logger.warning("health_check_redis_failed", error=str(exc))
        return f"error: {exc}"
