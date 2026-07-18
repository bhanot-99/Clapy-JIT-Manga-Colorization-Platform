"""Structured JSON logging — structlog + stdlib bridge.

Phase 1 P1.4.

Design goals:
  - Every log line is a single JSON object (machine-parseable).
  - request_id / correlation_id are injected automatically by the
    RequestIDMiddleware (Phase 1 P1.11) via structlog context vars.
  - Works identically in FastAPI, Celery workers, and pytest.
  - Idempotent: safe to call multiple times (e.g. reloaded in tests).

Usage::

    from src.config.logging import get_logger

    log = get_logger(__name__)
    log.info("page_colorized", manga_id="abc", page=3, latency_ms=420)
"""

from __future__ import annotations

import logging
import logging.config
import os
import sys
from typing import Any

import structlog
from structlog.types import EventDict, WrappedLogger

# ── Custom processors ─────────────────────────────────────────────────────────


def _drop_color_message(logger: WrappedLogger, method: str, event_dict: EventDict) -> EventDict:
    """Remove uvicorn's 'color_message' key — it's redundant in JSON logs."""
    event_dict.pop("color_message", None)
    return event_dict


def _add_app_context(logger: WrappedLogger, method: str, event_dict: EventDict) -> EventDict:
    """Inject static app-level fields into every log record."""
    event_dict.setdefault("app", "neural-palette")
    event_dict.setdefault("env", os.getenv("APP_ENV", "local"))
    return event_dict


# ── Setup ─────────────────────────────────────────────────────────────────────

_configured = False  # guard against double-configuration


def setup_logging(log_level: str | None = None) -> None:
    """Configure JSON logging for the whole process.

    Call once at application startup (e.g. inside FastAPI lifespan).
    Safe to call multiple times — only the first call takes effect unless
    force=True is passed internally by tests.
    """
    global _configured  # noqa: PLW0603
    if _configured:
        return

    level_name: str = (log_level or os.getenv("LOG_LEVEL", "INFO")).upper()
    level: int = getattr(logging, level_name, logging.INFO)

    # ── stdlib root logger ────────────────────────────────────────────
    root = logging.getLogger()
    root.setLevel(level)

    # Remove any handlers attached by uvicorn / pytest before we start.
    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    # Plain format — structlog will own the actual rendering.
    handler.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(handler)

    # Silence overly chatty third-party loggers in non-debug modes.
    if level > logging.DEBUG:
        for noisy in ("uvicorn.access", "httpx", "httpcore"):
            logging.getLogger(noisy).setLevel(logging.WARNING)

    # ── structlog ─────────────────────────────────────────────────────
    shared_processors: list[Any] = [
        # Merge context vars set by RequestIDMiddleware (request_id, etc.)
        structlog.contextvars.merge_contextvars,
        # Add level name and logger name.
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        # ISO-8601 timestamp.
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        # Render exception info as a dict if exc_info was passed.
        structlog.processors.format_exc_info,
        # Decode any bytes values to str.
        structlog.processors.UnicodeDecoder(),
        # Drop uvicorn's redundant color_message field.
        _drop_color_message,
        # Inject static app/env fields.
        _add_app_context,
    ]

    structlog.configure(
        processors=shared_processors
        + [
            # Final step: render everything as a compact JSON string.
            # stdlib.LoggerFactory hands this string to the stdlib StreamHandler.
            structlog.processors.JSONRenderer(),
        ],
        context_class=dict,
        # Use stdlib LoggerFactory so loggers have a .name attribute
        # (required by structlog.stdlib.add_logger_name).
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(level),
        cache_logger_on_first_use=True,
    )

    _configured = True


def reset_logging() -> None:
    """Reset the logging configuration (test helper only)."""
    global _configured  # noqa: PLW0603
    _configured = False
    structlog.reset_defaults()


def get_logger(name: str | None = None) -> Any:
    """Return a structlog bound logger.

    The returned logger emits JSON lines with all context vars
    (request_id, user_id, etc.) automatically merged in.

    Example::

        log = get_logger("clapy.services.colorization")
        log.info("inference_complete", page_id="p1", latency_ms=310)
    """
    return structlog.get_logger(name)
