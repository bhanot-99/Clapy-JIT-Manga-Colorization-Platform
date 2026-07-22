"""src/middleware/rate_limit.py

Purpose: Rate limiting middleware (PRD F-4.9), backed by ``slowapi``.
         Applies Architecture.md §10's per-IP backstop ("5 req/s per IP")
         as a global default across every route via ``SlowAPIMiddleware``.
         Exposed as a module-level ``limiter`` singleton (mirrors
         ``celery_app``/``connection_manager``'s status as one of the few
         allowed process-wide singletons, Architecture.md §5.1) so
         individual routes can opt out with ``@limiter.exempt`` — used for
         the health-check endpoints, since a throttled Kubernetes liveness
         probe would be a real production bug.

         The "60 req/min per user" tier from Architecture.md §10 is a
         finer, per-route limit keyed off the authenticated user's JWT
         `sub` claim rather than IP — applicable via
         ``@limiter.limit(...)`` decorators on individual endpoints once
         real content routes exist (Phase 8). Not applied here since no
         such route exists yet beyond health/websocket/metrics/root
         (rules.md B14 — no scope expansion onto routes that don't exist).
PRD: F-4.9
Phase: P6.11
"""

from __future__ import annotations

from fastapi import FastAPI
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from src.config.settings import get_settings

_settings = get_settings()

limiter = Limiter(key_func=get_remote_address, default_limits=[_settings.rate_limit_per_ip])


def install_rate_limiting(app: FastAPI) -> None:
    """Attach the shared ``limiter``, its exception handler, and its middleware.

    Args:
        app: The FastAPI application to instrument.
    """
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
