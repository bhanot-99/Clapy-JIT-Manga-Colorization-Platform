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

         The "60 req/min per user" tier from Architecture.md §10 (P10.7) is
         the finer, per-route limit keyed off the authenticated user's JWT
         `sub` claim rather than IP — ``user_or_ip_key`` below, applied via
         ``@limiter.limit(settings.rate_limit_per_user, key_func=user_or_ip_key,
         override_defaults=False)`` on every route that requires real auth
         (reader, library, admin). ``override_defaults=False`` is
         deliberate: without it slowapi *replaces* the route's global
         per-IP default with this one instead of stacking both tiers, which
         would silently drop the per-IP backstop on exactly the routes that
         most need it. Not applied to catalog's guest-accessible routes
         (`GET /manga`, `/manga/detail/{id}`) — those are public by design
         (F-5.6) and have no per-user identity to key on for an anonymous
         caller; they rely on the per-IP backstop alone, same as before.
PRD: F-4.9
Phase: P6.11, P10.7
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from src.config.security import decode_access_token
from src.config.settings import get_settings

_settings = get_settings()

limiter = Limiter(key_func=get_remote_address, default_limits=[_settings.rate_limit_per_ip])


def user_or_ip_key(request: Request) -> str:
    """Rate-limit key: the caller's JWT `sub` claim if present, else their IP.

    Used for the per-user tier so authenticated callers get their own
    60/minute bucket (Architecture.md §10) instead of sharing one IP-keyed
    bucket with every other user behind the same NAT/proxy — the exact
    failure mode P10.2's load test surfaced (100 virtual readers sharing
    one IP). Falls back to IP for a missing/malformed/expired token rather
    than raising here — token validity is the connected route's own
    dependency's job (`get_current_user_id`), not this key function's;
    this only needs *a* stable bucket key, not to enforce auth.
    """
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:]
        try:
            payload = decode_access_token(token)
        except Exception:  # noqa: BLE001 -- any decode failure just falls back to IP
            return get_remote_address(request)
        user_id = payload.get("sub")
        if user_id:
            return f"user:{user_id}"
    return get_remote_address(request)


def install_rate_limiting(app: FastAPI) -> None:
    """Attach the shared ``limiter``, its exception handler, and its middleware.

    Args:
        app: The FastAPI application to instrument.
    """
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
