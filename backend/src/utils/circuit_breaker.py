"""State-machine circuit breaker for external API calls.

Phase 1 P1.14.
PRD ref: F-4.8.

Three-state machine:
  CLOSED  → normal operation; failures are counted.
  OPEN    → upstream is down; calls fail-fast with CircuitOpenError.
  HALF_OPEN → one probe call is allowed through to test recovery.

Default thresholds (rules.md §2.5):
  - 3 failures within 60 s → OPEN for 300 s (5 min).

Usage::

    from src.utils.circuit_breaker import CircuitBreaker
    from src.utils.exceptions import ExternalAPIError

    _mangadex_cb = CircuitBreaker(name="mangadex")

    @_mangadex_cb
    async def fetch_chapter(url: str) -> bytes:
        ...

    # Or call directly:
    async def fetch_chapter(url: str) -> bytes:
        async with _mangadex_cb:
            return await httpx_client.get(url).aread()
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Coroutine
from enum import Enum, auto
from functools import wraps
from typing import Any, Literal, TypeVar

import structlog

from src.utils.exceptions import CircuitOpenError

logger = structlog.get_logger(__name__)

F = TypeVar("F", bound=Callable[..., Coroutine[Any, Any, Any]])


class _State(Enum):
    CLOSED = auto()
    OPEN = auto()
    HALF_OPEN = auto()


class CircuitBreaker:
    """Three-state circuit breaker for a single upstream dependency.

    Args:
        name:              Identifier used in logs and metrics (e.g. "mangadex").
        failure_threshold: Number of failures within ``window_seconds`` before
                           the circuit opens. Default: 3.
        window_seconds:    Rolling time window for counting failures. Default: 60.
        recovery_timeout:  Seconds the circuit stays OPEN before allowing a
                           probe (HALF_OPEN). Default: 300 (5 min).
        expected_exceptions: Tuple of exception types counted as failures.
                             Other exceptions propagate but are NOT counted.
                             Default: ``(Exception,)`` — count everything.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 3,
        window_seconds: float = 60.0,
        recovery_timeout: float = 300.0,
        expected_exceptions: tuple[type[BaseException], ...] = (Exception,),
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.window_seconds = window_seconds
        self.recovery_timeout = recovery_timeout
        self.expected_exceptions = expected_exceptions

        self._state: _State = _State.CLOSED
        self._failure_times: list[float] = []  # timestamps of recent failures
        self._opened_at: float = 0.0
        self._lock = asyncio.Lock()

    # ── Public state ───────────────────────────────────────────────────────────

    @property
    def state(self) -> str:
        """Return the current state name as a string."""
        return self._state.name

    @property
    def failure_count(self) -> int:
        """Return the number of failures in the current window."""
        return len(self._recent_failures())

    # ── Context-manager interface ──────────────────────────────────────────────

    async def __aenter__(self) -> CircuitBreaker:
        """Check the circuit state before executing a call.

        Raises:
            CircuitOpenError: If the circuit is OPEN (and recovery timeout
                              has not elapsed yet).
        """
        await self._check()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> Literal[False]:
        if exc_type is not None and issubclass(exc_type, self.expected_exceptions):
            await self._record_failure()
        elif exc_type is None:
            await self._record_success()
        # Always propagate the exception; we only observe it. Typed as
        # Literal[False] (not bool) so mypy can prove this context manager
        # never suppresses an exception — a bare `bool` return here makes
        # mypy treat any `return` inside an `async with` block on this
        # breaker as potentially unreachable ("Missing return statement").
        return False

    # ── Decorator interface ────────────────────────────────────────────────────

    def __call__(self, func: F) -> F:
        """Decorate an async function, wrapping each call with the breaker.

        Example::

            cb = CircuitBreaker("mangadex")

            @cb
            async def fetch(url: str) -> bytes: ...
        """

        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            async with self:
                return await func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    # ── Internal state machine ─────────────────────────────────────────────────

    def _recent_failures(self) -> list[float]:
        """Return failure timestamps within the current window."""
        cutoff = time.monotonic() - self.window_seconds
        return [t for t in self._failure_times if t > cutoff]

    async def _check(self) -> None:
        """Transition state if needed, then raise if OPEN."""
        async with self._lock:
            if self._state is _State.OPEN:
                elapsed = time.monotonic() - self._opened_at
                if elapsed >= self.recovery_timeout:
                    self._state = _State.HALF_OPEN
                    logger.info(
                        "circuit_half_open",
                        name=self.name,
                        elapsed_s=round(elapsed, 1),
                    )
                else:
                    raise CircuitOpenError(
                        f"Circuit '{self.name}' is OPEN. "
                        f"Retry after {self.recovery_timeout - elapsed:.0f} s.",
                        detail={
                            "name": self.name,
                            "opens_at": self._opened_at,
                            "recovery_timeout": self.recovery_timeout,
                        },
                    )

    async def _record_failure(self) -> None:
        """Count the failure and potentially open the circuit."""
        async with self._lock:
            self._failure_times = self._recent_failures()
            self._failure_times.append(time.monotonic())

            count = len(self._failure_times)
            logger.warning(
                "circuit_failure_recorded",
                name=self.name,
                failure_count=count,
                threshold=self.failure_threshold,
            )

            if self._state is _State.HALF_OPEN:
                # Probe failed — re-open immediately.
                self._trip()
            elif count >= self.failure_threshold:
                self._trip()

    async def _record_success(self) -> None:
        """Reset failure count on successful call."""
        async with self._lock:
            if self._state is _State.HALF_OPEN:
                self._failure_times.clear()
                self._state = _State.CLOSED
                logger.info("circuit_closed", name=self.name)
            elif self._state is _State.CLOSED:
                # Partial reset: only discard stale timestamps.
                self._failure_times = self._recent_failures()

    def _trip(self) -> None:
        """Transition to OPEN (must be called with self._lock held)."""
        self._state = _State.OPEN
        self._opened_at = time.monotonic()
        self._failure_times.clear()
        logger.error(
            "circuit_opened",
            name=self.name,
            recovery_timeout_s=self.recovery_timeout,
        )

    def reset(self) -> None:
        """Force the circuit back to CLOSED (test helper / admin use only).

        Args: None
        Returns: None
        """
        self._state = _State.CLOSED
        self._failure_times.clear()
        self._opened_at = 0.0
        logger.info("circuit_reset", name=self.name)
