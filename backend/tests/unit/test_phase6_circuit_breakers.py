"""tests/unit/test_phase6_circuit_breakers.py

P6.13 — Verifies the circuit breakers on MangaDex + Consumet (PRD F-4.8)
actually trip after repeated failures and short-circuit further calls.
Both clients already wrap their HTTP calls in a module-level CircuitBreaker
(built in P4.11 / P2.7 respectively) -- this closes a real coverage gap:
no prior test exercised the breaker actually opening for either client
(only the generic CircuitBreaker class itself, in test_utils.py), and
ConsumetClient had zero dedicated tests of any kind before this file.

PRD: F-4.8
Phase: P6.13
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

import src.services.consumet_client as consumet_module
import src.services.mangadex_client as mangadex_module
from src.services.consumet_client import ConsumetClient
from src.services.mangadex_client import MangaDexClient
from src.utils.exceptions import CircuitOpenError

# Captured before any monkeypatching -- ``httpx`` is one shared global module
# object, so patching ``consumet_module.httpx.AsyncClient`` patches this same
# name everywhere (including inside the fake factories below); they must
# construct the *real* class, not recurse into their own patched version.
_RealAsyncClient = httpx.AsyncClient


class TestMangaDexCircuitBreaker:
    @pytest.mark.asyncio
    async def test_repeated_failures_trip_breaker_and_next_call_short_circuits(self, monkeypatch):
        mangadex_module._mangadex_circuit_breaker.reset()
        monkeypatch.setattr(asyncio, "sleep", AsyncMock())  # skip real retry backoff delays

        def always_500(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500)

        # A single call retries internally (max_retries=3); by its last
        # attempt the breaker has already recorded 3 failures and tripped
        # OPEN, so the final raised exception is CircuitOpenError, not a
        # plain ExternalAPIError.
        async with MangaDexClient(transport=httpx.MockTransport(always_500)) as client:
            with pytest.raises(CircuitOpenError):
                await client.get_at_home_server("chapter-1")

        assert mangadex_module._mangadex_circuit_breaker.state == "OPEN"

        # A brand new call must short-circuit immediately -- the breaker
        # rejects it before any HTTP request is even attempted.
        call_count = {"n": 0}

        def counting_500(request: httpx.Request) -> httpx.Response:
            call_count["n"] += 1
            return httpx.Response(500)

        async with MangaDexClient(transport=httpx.MockTransport(counting_500)) as client2:
            with pytest.raises(CircuitOpenError):
                await client2.get_at_home_server("chapter-2")

        assert call_count["n"] == 0
        mangadex_module._mangadex_circuit_breaker.reset()


class TestConsumetCircuitBreaker:
    @pytest.mark.asyncio
    async def test_repeated_failures_trip_breaker_and_next_call_short_circuits(self, monkeypatch):
        consumet_module._consumet_circuit_breaker.reset()
        monkeypatch.setattr(asyncio, "sleep", AsyncMock())

        def always_500(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500)

        monkeypatch.setattr(
            consumet_module.httpx,
            "AsyncClient",
            lambda **kwargs: _RealAsyncClient(transport=httpx.MockTransport(always_500)),
        )

        async with ConsumetClient() as client:
            with pytest.raises(CircuitOpenError):
                await client.get_hls_url(anime_id="blue-lock", episode_num=1)

        assert consumet_module._consumet_circuit_breaker.state == "OPEN"

        call_count = {"n": 0}

        def counting_500(request: httpx.Request) -> httpx.Response:
            call_count["n"] += 1
            return httpx.Response(500)

        monkeypatch.setattr(
            consumet_module.httpx,
            "AsyncClient",
            lambda **kwargs: _RealAsyncClient(transport=httpx.MockTransport(counting_500)),
        )

        async with ConsumetClient() as client2:
            with pytest.raises(CircuitOpenError):
                await client2.get_hls_url(anime_id="blue-lock", episode_num=2)

        assert call_count["n"] == 0
        consumet_module._consumet_circuit_breaker.reset()
