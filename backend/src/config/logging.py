"""Structured JSON logging via structlog + python-json-logger.

Phase 1 P1.4: full implementation with request correlation IDs.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

import structlog


def setup_logging(log_level: str | None = None) -> None:
    """Configure JSON logging for the whole process.

    Idempotent: safe to call from app startup, Celery worker boot, and tests.
    """
    level = (log_level or os.getenv("LOG_LEVEL", "INFO")).upper()

    # Root stdlib logger
    root = logging.getLogger()
    root.setLevel(level)
    # Clear handlers added by uvicorn / pytest
    for h in list(root.handlers):
        root.removeHandler(h)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    root.addHandler(handler)

    # structlog
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer(),
        ],
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> Any:
    """Get a structlog logger bound to `name`."""
    return structlog.get_logger(name)
