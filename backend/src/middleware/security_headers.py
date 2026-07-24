"""Security headers middleware — sets defensive headers on every response.

Phase 10 P10.1.
PRD ref: F-4.9.

Adds the standard set of browser-enforced defensive headers that this API
was missing entirely: clickjacking protection, MIME-sniffing protection,
referrer leakage protection, and (in non-local environments only) HSTS.
CORS is handled separately by ``CORSMiddleware`` in ``main.py`` — this
middleware does not touch cross-origin behavior.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from src.config.settings import get_settings

_STATIC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Inject defensive headers into every response.

    Usage (in ``main.py``)::

        app.add_middleware(SecurityHeadersMiddleware)
    """

    async def dispatch(self, request: Request, call_next: object) -> Response:
        assert callable(call_next)

        response: Response = await call_next(request)

        for header, value in _STATIC_HEADERS.items():
            response.headers[header] = value

        # HSTS only makes sense once the app is actually served over HTTPS —
        # setting it in local dev (plain http://localhost) would just be
        # noise the browser ignores on a non-TLS origin, so gate it on env.
        if not get_settings().is_local:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"

        return response
