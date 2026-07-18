"""Custom exception hierarchy for Neural Palette.

Phase 1 P1.12.

All project-specific exceptions inherit from ``NeuralPaletteError`` so that
callers can catch the entire family with a single clause while still
letting unexpected exceptions propagate unhandled.

Rules (from rules.md §2.3):
  - Never catch bare ``Exception`` without re-raising.
  - Always use the narrowest applicable subclass when raising.
  - HTTP-layer handlers live in ``src/middleware/error_handler.py`` and
    translate these into JSON responses.
"""

from __future__ import annotations


class NeuralPaletteError(Exception):
    """Base class for all Neural Palette application errors.

    Args:
        message: Human-readable description of what went wrong.
        detail:  Optional structured payload (e.g. a dict with context).
    """

    def __init__(self, message: str = "", detail: object = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.message!r})"


# ── Configuration ──────────────────────────────────────────────────────────────


class ConfigurationError(NeuralPaletteError):
    """A required config value is missing or invalid.

    Do NOT retry on this; the operator must fix the environment.
    """


# ── Database ───────────────────────────────────────────────────────────────────


class DatabaseError(NeuralPaletteError):
    """Unrecoverable database error (connection lost, constraint violation, etc.)."""


# ── Cache ──────────────────────────────────────────────────────────────────────


class CacheError(NeuralPaletteError):
    """Redis or in-process cache operation failed."""


# ── External APIs ──────────────────────────────────────────────────────────────


class ExternalAPIError(NeuralPaletteError):
    """An upstream API (MangaDex, Consumet, S3) returned an error.

    Args:
        message:     Human-readable error description.
        status_code: HTTP status returned by the upstream, if any.
        detail:      Raw response body or structured context.
    """

    def __init__(
        self,
        message: str = "",
        status_code: int | None = None,
        detail: object = None,
    ) -> None:
        super().__init__(message, detail)
        self.status_code = status_code


class RateLimitError(ExternalAPIError):
    """Upstream returned 429 — we should back off and retry later."""


class CircuitOpenError(ExternalAPIError):
    """The circuit breaker is open; the call was not attempted.

    Raised by ``src/utils/circuit_breaker.py`` when the breaker is in
    the OPEN state. Callers should surface a cached or degraded response.
    """


# ── GPU / ML ───────────────────────────────────────────────────────────────────


class GPUError(NeuralPaletteError):
    """GPU-related failure (OOM, CUDA error, driver issue)."""


class InferenceError(NeuralPaletteError):
    """The colorization pipeline failed on one or more panels."""


class PanelDetectionError(InferenceError):
    """YOLOv8 panel segmentation failed."""


class TextDetectionError(InferenceError):
    """Tesseract OCR / text-bubble masking failed."""


class DNAExtractionError(NeuralPaletteError):
    """Anime DNA extraction pipeline failed (clustering, serialization, etc.)."""


# ── Validation ─────────────────────────────────────────────────────────────────


class ValidationError(NeuralPaletteError):
    """Input data failed schema or business-rule validation.

    Do NOT retry — the client must fix its request.
    """


# ── Auth ───────────────────────────────────────────────────────────────────────


class AuthenticationError(NeuralPaletteError):
    """Missing, expired, or invalid credentials."""


class AuthorizationError(NeuralPaletteError):
    """Valid credentials but insufficient permissions."""


# ── Service-layer catch-all ────────────────────────────────────────────────────


class ServiceError(NeuralPaletteError):
    """Generic service-layer failure.

    Use this only when no more specific subclass fits.
    Prefer the narrower exception types above.
    """
