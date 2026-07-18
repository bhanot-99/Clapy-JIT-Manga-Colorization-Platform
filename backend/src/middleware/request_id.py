"""Request-ID middleware — correlation IDs for every request.

Phase 1 P1.11.
PRD ref: F-4.6.

What it does:
  1. Reads ``X-Request-ID`` from the incoming request header.
  2. If absent, generates a fresh UUID4.
  3. Stores the ID in ``request.state.request_id`` (accessible to all
     downstream route handlers and exception handlers).
  4. Binds the ID to the structlog context-var store so that every log
     line emitted during this request automatically includes it.
  5. Echoes the ID back in the ``X-Request-ID`` response header so that
     clients and load-balancers can correlate logs.
"""

from __future__ import annotations

import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = structlog.get_logger(__name__)

_REQUEST_ID_HEADER = "X-Request-ID"


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Inject a correlation ID into every request/response cycle.

    Usage (in ``main.py``)::

        app.add_middleware(RequestIDMiddleware)

    The request_id is then available in any route handler::

        async def my_route(request: Request):
            rid = request.state.request_id
    """

    async def dispatch(self, request: Request, call_next: object) -> Response:
        """Extract or generate a request ID and propagate it.

        Args:
            request:   Incoming ASGI request.
            call_next: Next middleware / route handler callable.

        Returns:
            Response with ``X-Request-ID`` header set.
        """

        assert callable(call_next)

        # Prefer the caller-supplied ID (useful for distributed tracing).
        request_id: str = (
            request.headers.get(_REQUEST_ID_HEADER) or str(uuid.uuid4())
        )

        # Make it available on request.state for exception handlers + routes.
        request.state.request_id = request_id

        # Bind to structlog context vars — every log during this request
        # will include {"request_id": "..."} automatically.
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        logger.debug(
            "request_started",
            method=request.method,
            path=request.url.path,
            request_id=request_id,
        )

        response: Response = await call_next(request)  # type: ignore[arg-type]

        # Echo the ID back in the response so clients can correlate.
        response.headers[_REQUEST_ID_HEADER] = request_id

        logger.debug(
            "request_completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            request_id=request_id,
        )

        return response
