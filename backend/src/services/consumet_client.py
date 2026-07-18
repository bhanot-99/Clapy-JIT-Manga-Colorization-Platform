"""src/services/consumet_client.py

Purpose: ConsumetClient — fetches HLS stream URLs from the Consumet API
         for a given anime title/ID and episode number.

         Wraps all HTTP calls in the project's retry decorator and circuit
         breaker (rules.md §2.4, §2.5, A13).  Rate-limited to the
         configured daily quota (default 5 requests/day per PRD F-1.12).

PRD: F-1.6, F-4.8
Phase: P2.7
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx
import structlog

from src.config.settings import get_settings
from src.utils.circuit_breaker import CircuitBreaker
from src.utils.exceptions import (
    ExternalAPIError,
    RateLimitError,
    ServiceError,
    ValidationError,
)
from src.utils.retry import retry_with_backoff

logger = structlog.get_logger()

# Module-level circuit breaker — shared across all ConsumetClient instances
# in the same process.  Rules: 3 failures in 60 s → open for 5 min.
_consumet_circuit_breaker = CircuitBreaker(
    name="consumet",
    failure_threshold=3,
    window_seconds=60.0,
    recovery_timeout=300.0,
    expected_exceptions=(ExternalAPIError, httpx.HTTPError),
)


@dataclass(frozen=True)
class HLSStreamResult:
    """Result returned by :meth:`ConsumetClient.get_hls_url`.

    Attributes:
        anime_id:    The Consumet anime identifier.
        episode_num: The requested episode number.
        hls_url:     The M3U8 stream URL.
        provider:    The streaming provider name (e.g. ``"gogoanime"``).
        raw:         Full response dict from the Consumet API.
    """

    anime_id: str
    episode_num: int
    hls_url: str
    provider: str
    raw: dict


class _DailyRateLimiter:
    """Simple in-process daily request counter.

    Tracks how many requests have been made today (midnight reset).
    Not distributed — for single-process use only.

    Args:
        daily_quota: Maximum allowed requests per calendar day.
    """

    def __init__(self, daily_quota: int) -> None:
        self._quota = daily_quota
        self._count: int = 0
        self._reset_day: int = self._today()

    @staticmethod
    def _today() -> int:
        """Return the current day-of-year as an integer."""
        return int(time.time() // 86400)

    def check_and_increment(self) -> None:
        """Increment the counter, raising RateLimitError if quota exceeded.

        Resets the counter at midnight automatically.

        Raises:
            RateLimitError: If today's request count has reached *daily_quota*.
        """
        today = self._today()
        if today != self._reset_day:
            self._count = 0
            self._reset_day = today

        if self._count >= self._quota:
            raise RateLimitError(
                f"Consumet daily quota of {self._quota} requests exhausted. "
                "Resets at midnight UTC.",
                detail={"quota": self._quota, "count": self._count},
            )

        self._count += 1
        logger.debug(
            "consumet_rate_limit_tick",
            count=self._count,
            quota=self._quota,
        )

    @property
    def remaining(self) -> int:
        """Remaining requests allowed today.

        Returns:
            Number of requests left in today's quota.
        """
        return max(0, self._quota - self._count)


class ConsumetClient:
    """Async HTTP client for the Consumet anime streaming API.

    Fetches M3U8 HLS stream URLs for individual anime episodes.
    All requests are wrapped in:

    - A daily rate limiter (default 5/day per PRD F-1.12).
    - ``retry_with_backoff`` (3 retries, exponential back-off).
    - The module-level Consumet circuit breaker.

    Args:
        base_url:        Consumet API base URL. Defaults to settings value.
        daily_quota:     Max requests per day. Defaults to settings value.
        request_timeout: HTTP timeout in seconds. Defaults to 30.

    Example::

        async with ConsumetClient() as client:
            result = await client.get_hls_url(
                anime_id="blue-lock",
                episode_num=1,
                provider="gogoanime",
            )
            print(result.hls_url)
    """

    _DEFAULT_PROVIDER = "gogoanime"

    def __init__(
        self,
        base_url: str | None = None,
        daily_quota: int | None = None,
        request_timeout: float = 30.0,
    ) -> None:
        settings = get_settings()
        self._base_url = (base_url or settings.consumet_base_url).rstrip("/")
        self._daily_quota = daily_quota if daily_quota is not None else settings.consumet_rate_limit_per_day
        self._timeout = request_timeout
        self._rate_limiter = _DailyRateLimiter(self._daily_quota)
        self._client: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> ConsumetClient:
        """Open the underlying HTTP client session.

        Returns:
            self
        """
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            headers={
                "User-Agent": "NeuralPalette/2.0 (github.com/bhanot-99/Clapy-JIT-Manga-Colorization-Platform)",
                "Accept": "application/json",
            },
        )
        logger.debug("consumet_client_opened", base_url=self._base_url)
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Close the underlying HTTP client session.

        Args:
            exc_type: Exception type, if any.
            exc_val:  Exception value, if any.
            exc_tb:   Exception traceback, if any.
        """
        if self._client is not None:
            await self._client.aclose()
            self._client = None
            logger.debug("consumet_client_closed")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_hls_url(
        self,
        anime_id: str,
        episode_num: int,
        provider: str = _DEFAULT_PROVIDER,
    ) -> HLSStreamResult:
        """Fetch the M3U8 HLS stream URL for a specific episode.

        Combines:
        - Daily rate-limit check (before any network call).
        - Retry with exponential back-off on transient errors.
        - Circuit breaker protection.

        Args:
            anime_id:    Consumet anime slug/ID (e.g. ``"blue-lock"``).
            episode_num: Episode number to fetch (>= 1).
            provider:    Streaming provider. Defaults to ``"gogoanime"``.

        Returns:
            An :class:`HLSStreamResult` with the M3U8 URL.

        Raises:
            ValidationError:  If *anime_id* is empty or *episode_num* < 1.
            RateLimitError:   If the daily quota is exhausted.
            ExternalAPIError: If Consumet returns a non-200 response.
            ServiceError:     If the response is missing the expected M3U8 field.
        """
        if not anime_id or not anime_id.strip():
            raise ValidationError("anime_id must not be empty")
        if episode_num < 1:
            raise ValidationError(
                f"episode_num must be >= 1, got {episode_num}",
                detail={"episode_num": episode_num},
            )

        # Enforce daily quota BEFORE any network request.
        self._rate_limiter.check_and_increment()

        log = logger.bind(
            service="ConsumetClient",
            anime_id=anime_id,
            episode_num=episode_num,
            provider=provider,
        )
        log.info(
            "consumet_fetch_started",
            remaining_quota=self._rate_limiter.remaining,
        )

        return await self._fetch_with_retry(anime_id, episode_num, provider)

    async def get_search_results(self, query: str, provider: str = _DEFAULT_PROVIDER) -> list[dict]:
        """Search for anime by title.

        Args:
            query:    Search string (e.g. ``"blue lock"``).
            provider: Streaming provider. Defaults to ``"gogoanime"``.

        Returns:
            List of result dicts from the Consumet search endpoint.

        Raises:
            ValidationError:  If *query* is empty.
            ExternalAPIError: If Consumet returns a non-200 response.
        """
        if not query or not query.strip():
            raise ValidationError("Search query must not be empty")

        self._rate_limiter.check_and_increment()

        return await self._search_with_retry(query.strip(), provider)

    @property
    def remaining_quota(self) -> int:
        """Remaining Consumet API requests allowed today.

        Returns:
            Number of requests left before the daily cap is hit.
        """
        return self._rate_limiter.remaining

    # ------------------------------------------------------------------
    # Private: retry-decorated network calls
    # ------------------------------------------------------------------

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=60.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError, asyncio.TimeoutError),
    )
    async def _fetch_with_retry(
        self,
        anime_id: str,
        episode_num: int,
        provider: str,
    ) -> HLSStreamResult:
        """Inner fetcher, wrapped by retry decorator and circuit breaker.

        Args:
            anime_id:    Consumet anime slug.
            episode_num: Episode number.
            provider:    Streaming provider.

        Returns:
            An :class:`HLSStreamResult`.

        Raises:
            ExternalAPIError: On non-200 responses.
            ServiceError:     On missing HLS URL in response.
        """
        async with _consumet_circuit_breaker:
            return await self._do_fetch(anime_id, episode_num, provider)

    async def _do_fetch(
        self,
        anime_id: str,
        episode_num: int,
        provider: str,
    ) -> HLSStreamResult:
        """Execute the actual HTTP request to Consumet.

        Endpoint pattern: ``GET /anime/{provider}/watch/{anime_id}?ep={episode_num}``

        Args:
            anime_id:    Consumet anime slug.
            episode_num: Episode number.
            provider:    Streaming provider.

        Returns:
            An :class:`HLSStreamResult`.

        Raises:
            ExternalAPIError: On HTTP errors or non-200 status.
            ServiceError:     If the JSON response lacks an M3U8 source.
        """
        if self._client is None:
            raise ServiceError(
                "ConsumetClient must be used as an async context manager "
                "(async with ConsumetClient() as client: ...)"
            )

        url = f"{self._base_url}/anime/{provider}/watch/{anime_id}"
        params = {"ep": str(episode_num)}

        log = logger.bind(url=url, params=params)
        log.debug("consumet_http_request")

        try:
            response = await self._client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise ExternalAPIError(
                f"Consumet request timed out after {self._timeout} s",
                detail={"url": url},
            ) from exc
        except httpx.HTTPError as exc:
            raise ExternalAPIError(
                f"Consumet HTTP error: {exc}",
                detail={"url": url},
            ) from exc

        if response.status_code == 429:
            raise RateLimitError(
                "Consumet API returned 429 — backing off",
                status_code=429,
                detail={"url": url},
            )
        if response.status_code >= 400:
            raise ExternalAPIError(
                f"Consumet returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url, "body": response.text[:500]},
            )

        try:
            data: dict = response.json()
        except Exception as exc:
            raise ExternalAPIError(
                "Consumet response is not valid JSON",
                detail={"url": url, "body": response.text[:200]},
            ) from exc

        # Extract M3U8 URL — Consumet returns a ``sources`` list.
        hls_url = self._extract_hls_url(data)
        if not hls_url:
            raise ServiceError(
                "Consumet response contains no M3U8 source URL",
                detail={"url": url, "response_keys": list(data.keys())},
            )

        result = HLSStreamResult(
            anime_id=anime_id,
            episode_num=episode_num,
            hls_url=hls_url,
            provider=provider,
            raw=data,
        )

        log.info(
            "consumet_fetch_completed",
            hls_url=hls_url,
            provider=provider,
        )
        return result

    @retry_with_backoff(
        max_retries=2,
        base_delay=1.0,
        max_delay=30.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
    )
    async def _search_with_retry(self, query: str, provider: str) -> list[dict]:
        """Execute a search request with retry + circuit breaker.

        Args:
            query:    Search string.
            provider: Streaming provider.

        Returns:
            List of result dicts.

        Raises:
            ExternalAPIError: On HTTP errors.
        """
        async with _consumet_circuit_breaker:
            return await self._do_search(query, provider)

    async def _do_search(self, query: str, provider: str) -> list[dict]:
        """Execute the actual search HTTP request.

        Args:
            query:    Search string.
            provider: Streaming provider.

        Returns:
            List of result dicts from ``/results`` key in the response.

        Raises:
            ExternalAPIError: On non-200 HTTP status.
        """
        if self._client is None:
            raise ServiceError("ConsumetClient not opened; use async context manager.")

        url = f"{self._base_url}/anime/{provider}/{query}"
        log = logger.bind(url=url)
        log.debug("consumet_search_request")

        try:
            response = await self._client.get(url)
        except httpx.HTTPError as exc:
            raise ExternalAPIError(f"Consumet search HTTP error: {exc}", detail={"url": url}) from exc

        if response.status_code >= 400:
            raise ExternalAPIError(
                f"Consumet search returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"url": url},
            )

        try:
            data = response.json()
        except Exception as exc:
            raise ExternalAPIError("Consumet search response not valid JSON", detail={"url": url}) from exc

        results: list[dict] = data.get("results", [])
        log.info("consumet_search_completed", result_count=len(results))
        return results

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_hls_url(data: dict) -> str:
        """Extract the best M3U8 URL from a Consumet watch response.

        Consumet returns a ``sources`` list, each entry having a ``url`` and
        a ``quality`` field.  We prefer ``default`` or ``auto`` quality; if
        neither is present we return the first available URL.

        Args:
            data: Parsed JSON response dict from the Consumet watch endpoint.

        Returns:
            The best M3U8 URL, or an empty string if none found.
        """
        sources: list[dict] = data.get("sources", [])
        if not sources:
            return ""

        # Prefer quality markers in priority order.
        for preferred in ("default", "auto", "1080p", "720p", "480p", "360p"):
            for source in sources:
                if source.get("quality", "").lower() == preferred and source.get("url"):
                    return source["url"]

        # Fall back to the first source with any URL.
        for source in sources:
            if source.get("url"):
                return source["url"]

        return ""
