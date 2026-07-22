"""src/utils/correlation.py

Purpose: Distributed log correlation across the FastAPI process and Celery
         worker processes (PRD F-4.6). ``RequestIDMiddleware`` (P1.11)
         already binds ``request_id`` into structlog contextvars for every
         HTTP request, so all of that request's logs share one ID; this
         module extends the same ID across a process boundary:

           1. A router captures ``get_current_request_id()`` and passes it
              through ``dispatch_headers()`` as a Celery message header
              when it calls ``some_task.apply_async(..., headers=...)``.
           2. The worker-side task calls ``bind_task_request_id(self)`` at
              the very top of its body, which clears any stale contextvars
              left over from a prior task on this same worker process
              (mirroring ``RequestIDMiddleware``'s own ``clear_contextvars()``
              at request start) and re-binds ``request_id`` if the message
              carried one.

         Result: a page-colorization request's HTTP-side logs and its
         Celery-side logs share one ``request_id``, joinable in any log
         aggregator, without changing any task's business-logic signature.
PRD: F-4.6
Phase: P6.10
"""

from __future__ import annotations

import structlog
from celery import Task

logger = structlog.get_logger()

_REQUEST_ID_KEY = "request_id"


def get_current_request_id() -> str | None:
    """Read the request_id bound by RequestIDMiddleware for the current context.

    Returns:
        The bound request_id, or None outside an HTTP request (e.g. a
        cron-dispatched task with no originating request to correlate to).
    """
    value = structlog.contextvars.get_contextvars().get(_REQUEST_ID_KEY)
    return str(value) if value is not None else None


def dispatch_headers(request_id: str | None = None) -> dict[str, str]:
    """Build the ``apply_async(headers=...)`` payload carrying a request_id.

    Args:
        request_id: Explicit ID to propagate. Defaults to
                    :func:`get_current_request_id`.

    Returns:
        ``{"request_id": <id>}`` if an ID is available, else ``{}`` — an
        empty headers dict is a no-op for Celery.
    """
    rid = request_id if request_id is not None else get_current_request_id()
    return {_REQUEST_ID_KEY: rid} if rid else {}


def bind_task_request_id(task: Task) -> str | None:
    """Reset log context for a fresh task and re-bind a propagated request_id.

    Call once at the very top of a Celery task body — mirrors
    ``RequestIDMiddleware``'s ``clear_contextvars()`` + ``bind_contextvars()``
    pair so a worker process handling many tasks in sequence never leaks
    one task's request_id into the next task's logs.

    Args:
        task: The bound task instance (``self`` inside a ``bind=True`` task).

    Returns:
        The propagated request_id, or None if this task carried none (e.g.
        it was dispatched from a cron schedule, not an HTTP request).
    """
    structlog.contextvars.clear_contextvars()
    request_id = task.request.get(_REQUEST_ID_KEY) if task.request else None
    if request_id:
        structlog.contextvars.bind_contextvars(**{_REQUEST_ID_KEY: request_id})
    return request_id
