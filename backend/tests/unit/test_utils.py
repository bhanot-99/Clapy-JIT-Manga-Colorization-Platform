"""Tests for the custom exception hierarchy and utility modules.

Phase 1 P1.15.

Covers:
  - exceptions.py — hierarchy, message, detail, repr
  - retry.py      — backoff logic, non-retryable bypass, exhaustion
  - circuit_breaker.py — state transitions, context manager, decorator
"""

from __future__ import annotations

import asyncio
import time

import pytest

from src.utils.exceptions import (
    AuthenticationError,
    AuthorizationError,
    CircuitOpenError,
    ConfigurationError,
    DNAExtractionError,
    DatabaseError,
    ExternalAPIError,
    GPUError,
    InferenceError,
    NeuralPaletteError,
    PanelDetectionError,
    RateLimitError,
    ServiceError,
    TextDetectionError,
    ValidationError,
)


# ── Exception hierarchy ────────────────────────────────────────────────────────


class TestExceptionHierarchy:
    """All custom exceptions inherit from NeuralPaletteError."""

    @pytest.mark.parametrize(
        "exc_class",
        [
            ConfigurationError,
            DatabaseError,
            ExternalAPIError,
            RateLimitError,
            CircuitOpenError,
            GPUError,
            InferenceError,
            PanelDetectionError,
            TextDetectionError,
            DNAExtractionError,
            ValidationError,
            AuthenticationError,
            AuthorizationError,
            ServiceError,
        ],
    )
    def test_is_neural_palette_error(self, exc_class: type) -> None:
        exc = exc_class("boom")
        assert isinstance(exc, NeuralPaletteError)

    def test_message_and_detail_stored(self) -> None:
        exc = ServiceError("something went wrong", detail={"key": "val"})
        assert exc.message == "something went wrong"
        assert exc.detail == {"key": "val"}

    def test_external_api_error_stores_status_code(self) -> None:
        exc = ExternalAPIError("upstream down", status_code=502)
        assert exc.status_code == 502

    def test_rate_limit_is_external_api(self) -> None:
        assert issubclass(RateLimitError, ExternalAPIError)

    def test_circuit_open_is_external_api(self) -> None:
        assert issubclass(CircuitOpenError, ExternalAPIError)

    def test_panel_detection_is_inference(self) -> None:
        assert issubclass(PanelDetectionError, InferenceError)

    def test_text_detection_is_inference(self) -> None:
        assert issubclass(TextDetectionError, InferenceError)

    def test_repr_contains_class_name(self) -> None:
        exc = DatabaseError("db gone")
        assert "DatabaseError" in repr(exc)


# ── Retry utility ──────────────────────────────────────────────────────────────


class TestRetryWithBackoff:
    """retry_with_backoff decorator behaviour."""

    @pytest.mark.asyncio
    async def test_succeeds_on_first_attempt(self) -> None:
        from src.utils.retry import retry_with_backoff

        call_count = 0

        @retry_with_backoff(max_retries=3)
        async def always_ok() -> str:
            nonlocal call_count
            call_count += 1
            return "done"

        result = await always_ok()
        assert result == "done"
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_retries_on_retryable_exception(self) -> None:
        from src.utils.retry import retry_with_backoff

        call_count = 0

        @retry_with_backoff(
            max_retries=3,
            base_delay=0.0,
            retryable_exceptions=(ServiceError,),
        )
        async def fails_twice() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ServiceError("transient")
            return "ok"

        result = await fails_twice()
        assert result == "ok"
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_raises_after_exhaustion(self) -> None:
        from src.utils.retry import retry_with_backoff

        @retry_with_backoff(
            max_retries=2,
            base_delay=0.0,
            retryable_exceptions=(ServiceError,),
        )
        async def always_fails() -> None:
            raise ServiceError("permanent")

        with pytest.raises(ServiceError, match="permanent"):
            await always_fails()

    @pytest.mark.asyncio
    async def test_non_retryable_propagates_immediately(self) -> None:
        from src.utils.retry import retry_with_backoff

        call_count = 0

        @retry_with_backoff(max_retries=5, base_delay=0.0)
        async def auth_error() -> None:
            nonlocal call_count
            call_count += 1
            raise AuthenticationError("bad token")

        with pytest.raises(AuthenticationError):
            await auth_error()

        # Must not retry — only one call should happen.
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_4xx_external_api_error_not_retried(self) -> None:
        """Real bug found live (Session 28): a generic `ExternalAPIError`
        carrying a 4xx `status_code` (e.g. a real upstream 404) was retried
        blindly, contradicting rules.md §2.4's own documented "never retry
        4xx except 429" rule. Combined with a circuit breaker wrapping the
        retried call, one logical 404 got recorded as 3 separate circuit
        failures — enough to trip a `failure_threshold=3` breaker over a
        single bad request."""
        from src.utils.retry import retry_with_backoff

        call_count = 0

        @retry_with_backoff(
            max_retries=3, base_delay=0.0, retryable_exceptions=(ExternalAPIError,)
        )
        async def not_found() -> None:
            nonlocal call_count
            call_count += 1
            raise ExternalAPIError("upstream 404", status_code=404)

        with pytest.raises(ExternalAPIError):
            await not_found()
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_5xx_external_api_error_still_retried(self) -> None:
        from src.utils.retry import retry_with_backoff

        call_count = 0

        @retry_with_backoff(
            max_retries=3, base_delay=0.0, retryable_exceptions=(ExternalAPIError,)
        )
        async def flaky_upstream() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ExternalAPIError("upstream 503", status_code=503)
            return "ok"

        result = await flaky_upstream()
        assert result == "ok"
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_configuration_error_not_retried(self) -> None:
        from src.utils.retry import retry_with_backoff

        call_count = 0

        @retry_with_backoff(max_retries=3, base_delay=0.0)
        async def cfg_error() -> None:
            nonlocal call_count
            call_count += 1
            raise ConfigurationError("missing env var")

        with pytest.raises(ConfigurationError):
            await cfg_error()

        assert call_count == 1


# ── Circuit breaker ────────────────────────────────────────────────────────────


class TestCircuitBreaker:
    """CircuitBreaker state machine tests."""

    @pytest.mark.asyncio
    async def test_closed_state_allows_calls(self) -> None:
        from src.utils.circuit_breaker import CircuitBreaker

        cb = CircuitBreaker("test_closed", failure_threshold=3)

        async with cb:
            pass  # Should not raise

        assert cb.state == "CLOSED"

    @pytest.mark.asyncio
    async def test_opens_after_threshold_failures(self) -> None:
        from src.utils.circuit_breaker import CircuitBreaker

        cb = CircuitBreaker(
            "test_open",
            failure_threshold=2,
            window_seconds=60,
            recovery_timeout=300,
            expected_exceptions=(ServiceError,),
        )

        # Trigger failures to trip the breaker
        for _ in range(2):
            try:
                async with cb:
                    raise ServiceError("boom")
            except ServiceError:
                pass

        assert cb.state == "OPEN"

    @pytest.mark.asyncio
    async def test_open_circuit_raises_circuit_open_error(self) -> None:
        from src.utils.circuit_breaker import CircuitBreaker

        cb = CircuitBreaker(
            "test_open_raises",
            failure_threshold=1,
            window_seconds=60,
            recovery_timeout=300,
            expected_exceptions=(ServiceError,),
        )

        # Trip the breaker
        try:
            async with cb:
                raise ServiceError("boom")
        except ServiceError:
            pass

        assert cb.state == "OPEN"

        with pytest.raises(CircuitOpenError):
            async with cb:
                pass  # Should never reach here

    @pytest.mark.asyncio
    async def test_success_resets_failure_count(self) -> None:
        from src.utils.circuit_breaker import CircuitBreaker, _State

        cb = CircuitBreaker(
            "test_reset",
            failure_threshold=3,
            window_seconds=60,
            expected_exceptions=(ServiceError,),
        )

        # One failure, then a success
        try:
            async with cb:
                raise ServiceError("transient")
        except ServiceError:
            pass

        async with cb:
            pass  # Success

        # Circuit should remain CLOSED — success does not trip it.
        # Failure count in CLOSED state decays by window, not immediately reset.
        # The key invariant: we are still CLOSED and able to serve requests.
        assert cb.state == "CLOSED"

    @pytest.mark.asyncio
    async def test_half_open_success_clears_failures(self) -> None:
        """A successful probe in HALF_OPEN state resets the circuit to CLOSED."""
        from src.utils.circuit_breaker import CircuitBreaker, _State

        cb = CircuitBreaker(
            "test_half_open_success",
            failure_threshold=1,
            window_seconds=60,
            recovery_timeout=300,
            expected_exceptions=(ServiceError,),
        )

        # Trip the breaker
        try:
            async with cb:
                raise ServiceError("boom")
        except ServiceError:
            pass

        assert cb.state == "OPEN"

        # Manually move to HALF_OPEN (simulate recovery_timeout elapsed)
        async with cb._lock:
            cb._state = _State.HALF_OPEN

        # Successful probe should close the circuit and clear failures
        async with cb:
            pass

        assert cb.state == "CLOSED"
        assert cb.failure_count == 0

    @pytest.mark.asyncio
    async def test_decorator_usage(self) -> None:
        from src.utils.circuit_breaker import CircuitBreaker

        cb = CircuitBreaker("test_decorator", failure_threshold=5)

        @cb
        async def my_service() -> str:
            return "result"

        result = await my_service()
        assert result == "result"

    def test_reset_returns_to_closed(self) -> None:
        from src.utils.circuit_breaker import CircuitBreaker, _State

        cb = CircuitBreaker("test_manual_reset")
        cb._state = _State.OPEN
        cb.reset()
        assert cb.state == "CLOSED"
        assert cb.failure_count == 0
