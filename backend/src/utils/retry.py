"""Exponential-backoff retry decorator with jitter.

Phase 1 P1.13.
PRD ref: F-1.13.

Rules (rules.md §2.4):
  - Never retry on 4xx (except 429).
  - Never retry AuthenticationError, ValidationError, ConfigurationError.
  - Defaults: max_retries=3, base_delay=1.0 s, max_delay=60 s, jitter=True.

Usage::

    from src.utils.retry import retry_with_backoff
    from src.utils.exceptions import ExternalAPIError

    @retry_with_backoff(max_retries=3, retryable_exceptions=(ExternalAPIError,))
    async def fetch_page(url: str) -> bytes:
        ...
"""

from __future__ import annotations

import asyncio
import functools
import random
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

import structlog

from src.utils.exceptions import (
    AuthenticationError,
    AuthorizationError,
    CircuitOpenError,
    ConfigurationError,
    RateLimitError,
    ValidationError,
)

logger = structlog.get_logger(__name__)

F = TypeVar("F", bound=Callable[..., Coroutine[Any, Any, Any]])

# Exceptions that must NEVER be retried — they require human/operator action.
_NON_RETRYABLE: tuple[type[BaseException], ...] = (
    AuthenticationError,
    AuthorizationError,
    ConfigurationError,
    ValidationError,
    CircuitOpenError,
)


def _compute_delay(
    attempt: int,
    base_delay: float,
    max_delay: float,
    jitter: bool,
) -> float:
    """Return the sleep duration for the given attempt (0-indexed).

    Args:
        attempt:    Current attempt index (0 = first retry).
        base_delay: Base delay in seconds.
        max_delay:  Maximum delay cap in seconds.
        jitter:     If True, add random ±25 % jitter to prevent thundering herd.

    Returns:
        Sleep duration in seconds.
    """
    delay = min(base_delay * (2**attempt), max_delay)
    if jitter:
        delay *= 1 + random.uniform(-0.25, 0.25)
    return max(0.0, delay)


def retry_with_backoff(
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    jitter: bool = True,
    retryable_exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[F], F]:
    """Decorator: retry an async function with exponential back-off.

    Args:
        max_retries:          Maximum number of additional attempts after the
                              first failure (total calls = max_retries + 1).
        base_delay:           Initial sleep in seconds before the first retry.
        max_delay:            Upper bound on the sleep between retries.
        jitter:               Add ±25 % random jitter to prevent thundering herd.
        retryable_exceptions: Tuple of exception types that trigger a retry.
                              Non-retryable exceptions (see ``_NON_RETRYABLE``)
                              always propagate immediately regardless of this list.

    Returns:
        Decorator that wraps an async coroutine function.

    Raises:
        The last exception raised by the decorated function if all retries
        are exhausted.

    Example::

        @retry_with_backoff(max_retries=3, retryable_exceptions=(ExternalAPIError,))
        async def call_mangadex(endpoint: str) -> dict:
            ...
    """

    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: BaseException | None = None

            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)

                except _NON_RETRYABLE as exc:
                    # Never retry these — propagate immediately.
                    logger.debug(
                        "retry_skipped_non_retryable",
                        func=func.__qualname__,
                        exc_type=type(exc).__name__,
                    )
                    raise

                except RateLimitError as exc:
                    # 429 is always retryable but we should honour Retry-After
                    # if available (callers can embed it in the exception).
                    last_exc = exc
                    if attempt >= max_retries:
                        break
                    delay = _compute_delay(attempt, base_delay * 2, max_delay, jitter)
                    logger.warning(
                        "retry_rate_limited",
                        func=func.__qualname__,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        delay_s=round(delay, 2),
                    )
                    await asyncio.sleep(delay)

                except retryable_exceptions as exc:
                    # A definitive 4xx (other than 429, already handled above)
                    # can never succeed by retrying the exact same request —
                    # rules.md §2.4's own documented rule ("never retry on
                    # 4xx except 429") was previously undocumented-but-not-
                    # enforced here: any generic `ExternalAPIError` (e.g. a
                    # real MangaDex 404) was retried blindly. Found live
                    # (Session 28): a single bad manga-id lookup retried 3x,
                    # and since each retry re-enters the caller's circuit
                    # breaker context fresh, that one logical failure was
                    # recorded as 3 separate circuit failures — enough to
                    # trip `failure_threshold=3` and take down all of
                    # MangaDex access for 5 minutes over one bad request.
                    status_code = getattr(exc, "status_code", None)
                    if status_code is not None and 400 <= status_code < 500:
                        logger.debug(
                            "retry_skipped_non_retryable_4xx",
                            func=func.__qualname__,
                            exc_type=type(exc).__name__,
                            status_code=status_code,
                        )
                        raise

                    last_exc = exc
                    if attempt >= max_retries:
                        break
                    delay = _compute_delay(attempt, base_delay, max_delay, jitter)
                    logger.warning(
                        "retry_attempt",
                        func=func.__qualname__,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        delay_s=round(delay, 2),
                        exc_type=type(exc).__name__,
                        error=str(exc),
                    )
                    await asyncio.sleep(delay)

            logger.error(
                "retry_exhausted",
                func=func.__qualname__,
                max_retries=max_retries,
                exc_type=type(last_exc).__name__ if last_exc else "unknown",
                error=str(last_exc),
            )
            if last_exc is not None:
                raise last_exc
            raise RuntimeError(f"{func.__qualname__}: retry loop exited without exception")

        return wrapper  # type: ignore[return-value]

    return decorator
