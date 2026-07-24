"""Global exception → JSON response middleware.

Phase 1 P1.10.
PRD ref: F-4.6.

Catches all unhandled exceptions from the route layer and turns them into
well-structured JSON responses.  HTTP-specific exceptions (HTTPException,
RequestValidationError) are handled first so they keep their intended status
codes.  All other exceptions are collapsed to 500 with no stack-trace exposure
in non-local environments.

Error response shape::

    {
        "error": "NeuralPaletteError",
        "message": "Human-readable description",
        "request_id": "uuid-from-request-id-middleware",
        "detail": null  # or structured context when available
    }
"""

from __future__ import annotations

import structlog
from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from src.utils.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NeuralPaletteError,
    ValidationError,
)

logger = structlog.get_logger(__name__)


# ── FastAPI exception handlers (register on `app`) ────────────────────────────
# These are NOT middleware — register them with `app.add_exception_handler()`.


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Handle FastAPI / Starlette HTTPException instances.

    Preserves the original status code and detail message.

    Args:
        request: Incoming ASGI request.
        exc:     The raised HTTPException.

    Returns:
        JSONResponse with the exception's status code and detail.
    """
    request_id: str = request.state.__dict__.get("request_id", "")
    logger.info(
        "http_exception",
        status_code=exc.status_code,
        detail=exc.detail,
        path=request.url.path,
        request_id=request_id,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": "HTTPException",
            "message": exc.detail,
            "request_id": request_id,
            "detail": None,
        },
    )


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Handle Pydantic request-body / query-param validation errors.

    Args:
        request: Incoming ASGI request.
        exc:     The raised RequestValidationError.

    Returns:
        422 JSONResponse with per-field error details.
    """
    request_id: str = request.state.__dict__.get("request_id", "")
    logger.info(
        "request_validation_error",
        errors=exc.errors(),
        path=request.url.path,
        request_id=request_id,
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "ValidationError",
            "message": "Request validation failed.",
            "request_id": request_id,
            "detail": exc.errors(),
        },
    )


async def neural_palette_exception_handler(
    request: Request,
    exc: NeuralPaletteError,
) -> JSONResponse:
    """Map custom NeuralPaletteError subclasses to HTTP status codes.

    Args:
        request: Incoming ASGI request.
        exc:     The raised NeuralPaletteError (or subclass).

    Returns:
        JSONResponse with an appropriate 4xx/5xx status code.
    """
    request_id: str = request.state.__dict__.get("request_id", "")
    status_code = _resolve_status(exc)

    # 5xx → ERROR; 4xx → WARNING (expected client mistakes)
    if status_code >= 500:
        logger.error(
            "neural_palette_error",
            exc_type=type(exc).__name__,
            error=exc.message,
            status_code=status_code,
            path=request.url.path,
            request_id=request_id,
        )
    else:
        logger.warning(
            "neural_palette_client_error",
            exc_type=type(exc).__name__,
            error=exc.message,
            status_code=status_code,
            path=request.url.path,
            request_id=request_id,
        )

    return JSONResponse(
        status_code=status_code,
        content={
            "error": type(exc).__name__,
            "message": exc.message or str(exc),
            "request_id": request_id,
            "detail": (
                exc.detail
                if isinstance(exc.detail, (dict, list, str, int, float, bool, type(None)))
                else str(exc.detail)
            ),
        },
    )


def _resolve_status(exc: NeuralPaletteError) -> int:
    """Map exception type to HTTP status code.

    Args:
        exc: The raised NeuralPaletteError subclass.

    Returns:
        HTTP status integer.
    """
    from src.utils.exceptions import (
        CircuitOpenError,
        ConfigurationError,
        DatabaseError,
        DNAExtractionError,
        ExternalAPIError,
        GPUError,
        InferenceError,
        RateLimitError,
    )

    if isinstance(exc, AuthenticationError):
        return status.HTTP_401_UNAUTHORIZED
    if isinstance(exc, AuthorizationError):
        return status.HTTP_403_FORBIDDEN
    if isinstance(exc, ValidationError):
        return status.HTTP_422_UNPROCESSABLE_ENTITY
    if isinstance(exc, RateLimitError):
        return status.HTTP_429_TOO_MANY_REQUESTS
    if isinstance(exc, CircuitOpenError):
        return status.HTTP_503_SERVICE_UNAVAILABLE
    if isinstance(exc, (ExternalAPIError, DatabaseError)):
        return status.HTTP_502_BAD_GATEWAY
    if isinstance(exc, (GPUError, InferenceError, DNAExtractionError)):
        return status.HTTP_500_INTERNAL_SERVER_ERROR
    if isinstance(exc, ConfigurationError):
        return status.HTTP_500_INTERNAL_SERVER_ERROR
    return status.HTTP_500_INTERNAL_SERVER_ERROR


# ── Catch-all middleware (last resort) ─────────────────────────────────────────


class UnhandledExceptionMiddleware(BaseHTTPMiddleware):
    """Catch any exception that slipped past the exception handlers.

    This is a safety net — the exception handlers above should catch
    everything we know about.  This middleware handles the truly unexpected.

    Logs at CRITICAL level and returns a generic 500 with no internal detail
    in non-local environments.
    """

    async def dispatch(self, request: Request, call_next: object) -> Response:
        """Process the request, catching any unhandled exception.

        Args:
            request:   Incoming ASGI request.
            call_next: Next middleware / route handler.

        Returns:
            Response from downstream, or a 500 JSONResponse on error.
        """

        assert callable(call_next)
        try:
            return await call_next(request)
        except Exception as exc:
            request_id: str = request.state.__dict__.get("request_id", "")
            logger.critical(
                "unhandled_exception",
                exc_type=type(exc).__name__,
                error=str(exc),
                path=request.url.path,
                request_id=request_id,
                exc_info=True,
            )
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "error": "InternalServerError",
                    "message": "An unexpected error occurred.",
                    "request_id": request_id,
                    "detail": None,
                },
            )
