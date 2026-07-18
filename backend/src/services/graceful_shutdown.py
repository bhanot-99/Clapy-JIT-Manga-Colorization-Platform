"""src/services/graceful_shutdown.py

Purpose: P2.9 — Graceful termination helpers.

Provides:
  - ``register_shutdown_handlers()``  — installs SIGTERM / SIGINT handlers
    that set a shared ``_shutdown_requested`` flag.
  - ``is_shutdown_requested()``       — poll-able predicate.
  - ``ShutdownAwareIterator``         — wraps any frame-yielding iterator and
    stops cleanly when shutdown is requested.
  - Context-manager mixins / audited ``close()`` wrappers for all P2 strategies.

Rules (rules.md §2.6):
  - SIGTERM must flush any in-progress batch before exit.
  - Never swallow KeyboardInterrupt — re-raise after cleanup.
  - All close() methods must be idempotent.

PRD: F-1.6
Phase: P2.9
"""

from __future__ import annotations

import signal
import threading
from collections.abc import Iterator
from typing import TypeVar

import structlog

from src.utils.exceptions import ServiceError

logger = structlog.get_logger()

# ── Module-level shutdown flag (thread-safe) ──────────────────────────────────

_shutdown_event = threading.Event()
_handlers_registered = False
_handlers_lock = threading.Lock()

T = TypeVar("T")


def register_shutdown_handlers() -> None:
    """Install SIGTERM and SIGINT handlers that signal graceful shutdown.

    Idempotent — safe to call multiple times; handlers are only installed once.

    After calling this, any :class:`ShutdownAwareIterator` or code polling
    :func:`is_shutdown_requested` will stop cleanly on the first signal.

    Raises:
        ServiceError: If signal handlers cannot be registered (e.g. in a
                      non-main thread on some platforms).

    Example::

        register_shutdown_handlers()
        extractor = LocalFrameExtractor("/data/ep.mp4")
        for frame_index, frame in ShutdownAwareIterator(extractor.extract()):
            process(frame)
    """
    global _handlers_registered  # noqa: PLW0603

    with _handlers_lock:
        if _handlers_registered:
            logger.debug("shutdown_handlers_already_registered")
            return

        try:
            signal.signal(signal.SIGTERM, _handle_signal)
            signal.signal(signal.SIGINT, _handle_signal)
            _handlers_registered = True
            logger.info("shutdown_handlers_registered", signals=["SIGTERM", "SIGINT"])
        except (OSError, ValueError) as exc:
            # ValueError is raised when not on the main thread.
            raise ServiceError(
                f"Cannot register signal handlers: {exc}. "
                "register_shutdown_handlers() must be called from the main thread.",
                detail={"error": str(exc)},
            ) from exc


def is_shutdown_requested() -> bool:
    """Return True if a shutdown signal has been received.

    Returns:
        True when SIGTERM or SIGINT has been caught since the last
        :func:`reset_shutdown_flag` call, False otherwise.
    """
    return _shutdown_event.is_set()


def reset_shutdown_flag() -> None:
    """Clear the shutdown flag (for use in tests only).

    Clears the internal event so that :func:`is_shutdown_requested` returns
    False again.  **Do not call this in production code.**
    """
    _shutdown_event.clear()
    logger.debug("shutdown_flag_reset")


def _handle_signal(signum: int, _frame: object) -> None:
    """Internal signal handler — sets the shutdown event.

    Args:
        signum: The signal number received.
        _frame: Current stack frame (unused).
    """
    sig_name = signal.Signals(signum).name
    logger.warning("shutdown_signal_received", signal=sig_name)
    _shutdown_event.set()


# ── ShutdownAwareIterator ─────────────────────────────────────────────────────


class ShutdownAwareIterator(Iterator[T]):
    """Wraps a frame iterator and stops iteration when shutdown is requested.

    Designed to wrap the output of :meth:`~LocalFrameExtractor.extract` or
    :meth:`~HLSStreamExtractor.extract` so that a SIGTERM during a long
    extraction stops the loop cleanly rather than killing the process mid-batch.

    Args:
        inner:   The underlying iterator of ``(frame_index, frame)`` pairs.
        on_stop: Optional callback invoked when shutdown is detected before
                 the iterator is exhausted.  Useful for flushing partial state.

    Example::

        register_shutdown_handlers()
        extractor = LocalFrameExtractor("/data/ep.mp4")
        collector = BatchCollector("/data/batches/ep", batch_size=100)

        for frame_index, frame in ShutdownAwareIterator(extractor.extract()):
            collector.add(frame_index, frame)

        collector.finalise()   # flush remaining frames before exit
    """

    def __init__(
        self,
        inner: Iterator[T],
        on_stop: object = None,
    ) -> None:
        self._inner = inner
        self._on_stop = on_stop
        self._stopped = False

    def __iter__(self) -> ShutdownAwareIterator[T]:
        """Return self as the iterator.

        Returns:
            self
        """
        return self

    def __next__(self) -> T:
        """Return the next item, or stop if shutdown was requested.

        Returns:
            The next item from the inner iterator.

        Raises:
            StopIteration: When the inner iterator is exhausted OR a shutdown
                           signal has been received.
        """
        if is_shutdown_requested() and not self._stopped:
            self._stopped = True
            logger.warning("shutdown_aware_iterator_stopping", reason="shutdown_signal")
            if callable(self._on_stop):
                try:
                    self._on_stop()
                except Exception as exc:  # noqa: BLE001
                    logger.error(
                        "shutdown_on_stop_callback_error",
                        error=str(exc),
                        exc_info=True,
                    )
            raise StopIteration

        return next(self._inner)


# ── Audited close() helpers ───────────────────────────────────────────────────


def safe_close(resource: object, name: str = "") -> None:
    """Call ``resource.close()`` if it exists, logging and suppressing errors.

    This is the standard way to close any P2 strategy or extractor from a
    ``finally`` block without risking a secondary exception masking the original.

    Args:
        resource: Any object with a ``close()`` method.
        name:     Human-readable label for log messages.

    Example::

        strategy = LocalFileStrategy("/data/ep.mp4")
        try:
            for idx, frame in strategy.get_frames():
                ...
        finally:
            safe_close(strategy, name="LocalFileStrategy")
    """
    close_fn = getattr(resource, "close", None)
    if not callable(close_fn):
        logger.debug("safe_close_no_method", resource_type=type(resource).__name__, name=name)
        return

    try:
        close_fn()
        logger.debug("safe_close_ok", name=name or type(resource).__name__)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "safe_close_error",
            name=name or type(resource).__name__,
            error=str(exc),
            error_type=type(exc).__name__,
        )


class CloseMixin:
    """Mixin that adds a validated, idempotent ``close()`` pattern.

    Subclasses should:
    1. Set ``self._closed = False`` in ``__init__``.
    2. Implement ``_do_close()`` with the actual teardown logic.
    3. Call ``super().__init__()`` before the ``_closed`` assignment.

    The provided ``close()`` method is:
    - **Idempotent**: safe to call multiple times.
    - **Logged**: emits debug logs on first close and warnings on repeat calls.
    - **Exception-safe**: catches and logs errors from ``_do_close()``.

    Example::

        class MyStrategy(CloseMixin):
            def __init__(self):
                super().__init__()
                self._closed = False
                self._handle = open_something()

            def _do_close(self):
                self._handle.release()
    """

    _closed: bool = False

    def close(self) -> None:
        """Release resources held by this object.

        Idempotent — safe to call multiple times.  Calls :meth:`_do_close`
        on the first invocation and logs a warning on subsequent calls.
        """
        if self._closed:
            logger.debug(
                "close_already_called",
                resource=type(self).__name__,
            )
            return

        try:
            self._do_close()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "close_error",
                resource=type(self).__name__,
                error=str(exc),
                error_type=type(exc).__name__,
            )
        finally:
            self._closed = True
            logger.debug("close_completed", resource=type(self).__name__)

    def _do_close(self) -> None:
        """Override in subclasses to implement actual resource teardown.

        The default implementation is a no-op.
        """
