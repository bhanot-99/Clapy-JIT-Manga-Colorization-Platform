"""src/services/google_oauth_client.py

Purpose: Google OAuth 2.0 + OIDC client — Authorization Code Flow with
         PKCE, backend-mediated (F-5.12, ADR-0015). Three responsibilities:

           1. Build the authorization URL the browser is redirected to
              (`/auth/google/login`).
           2. Exchange an authorization code + PKCE `code_verifier` for
              tokens (`/auth/google/callback`) — an external HTTP call, so
              wrapped in the same retry/circuit-breaker pattern every other
              upstream call in this codebase uses (rules.md A13), matching
              `MangaDexClient`'s own style.
           3. Verify the returned ID token's signature against Google's
              JWKS and extract the caller's identity — no new dependency
              needed: `pyjwt` (already installed for our own JWT minting)
              ships `PyJWKClient` for exactly this.

         PKCE `code_verifier`/`state` pairs are short-lived, one-time-use
         server state — stored in Redis (`oauth:google:state:{state}`),
         not held in process memory (this API is stateless, Architecture.md
         principle #1) and not persisted to Postgres (they're meaningless
         after ~10 minutes).
PRD: F-5.12
Phase: P9 (P9.2, P9.3)
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt
import structlog
from redis.asyncio import Redis

from src.config.settings import get_settings
from src.utils.circuit_breaker import CircuitBreaker
from src.utils.exceptions import (
    AuthenticationError,
    ExternalAPIError,
    RateLimitError,
    ValidationError,
)
from src.utils.retry import retry_with_backoff

logger = structlog.get_logger()

_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
_ACCEPTED_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})

_STATE_KEY_PREFIX = "oauth:google:state:"

_google_circuit_breaker = CircuitBreaker(
    name="google_oauth",
    failure_threshold=3,
    window_seconds=60.0,
    recovery_timeout=300.0,
    expected_exceptions=(ExternalAPIError, httpx.HTTPError),
)

# Reused across requests — jwks_client caches Google's signing keys internally
# and refreshes them as needed; no benefit to recreating it per call.
_jwks_client = jwt.PyJWKClient(_JWKS_URI)


@dataclass(frozen=True)
class PKCEPair:
    """A generated PKCE challenge/verifier pair plus its CSRF `state`."""

    state: str
    code_verifier: str
    code_challenge: str


@dataclass(frozen=True)
class GoogleIdentity:
    """The verified identity extracted from a Google ID token.

    Attributes:
        sub:         Google's stable per-account subject identifier.
        email:       Account email.
        name:        Display name, if Google's token included one.
        avatar_url:  Profile picture URL, if Google's token included one.
    """

    sub: str
    email: str
    name: str | None
    avatar_url: str | None


def _b64url(raw: bytes) -> str:
    """Base64url-encode without padding, per RFC 7636's PKCE encoding."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generate_pkce_pair() -> PKCEPair:
    """Generate a fresh `state` + PKCE `code_verifier`/`code_challenge` (S256).

    Returns:
        A :class:`PKCEPair`. Callers persist `state` -> `code_verifier` in
        Redis (see `store_code_verifier`) before redirecting the browser.
    """
    state = _b64url(secrets.token_bytes(32))
    code_verifier = _b64url(secrets.token_bytes(32))
    code_challenge = _b64url(hashlib.sha256(code_verifier.encode("ascii")).digest())
    return PKCEPair(state=state, code_verifier=code_verifier, code_challenge=code_challenge)


async def store_code_verifier(redis: Redis, state: str, code_verifier: str) -> None:
    """Persist a `state` -> `code_verifier` mapping in Redis, TTL-bounded."""
    settings = get_settings()
    await redis.set(
        f"{_STATE_KEY_PREFIX}{state}", code_verifier, ex=settings.oauth_state_ttl_seconds
    )


async def consume_code_verifier(redis: Redis, state: str) -> str:
    """Fetch and delete the `code_verifier` for *state* — one-time use.

    Raises:
        ValidationError: *state* is unknown, expired, or already consumed.
    """
    key = f"{_STATE_KEY_PREFIX}{state}"
    verifier = await redis.get(key)
    if verifier is None:
        raise ValidationError("Unknown, expired, or already-used OAuth state.")
    await redis.delete(key)
    return verifier.decode("utf-8") if isinstance(verifier, bytes) else str(verifier)


def build_authorization_url(state: str, code_challenge: str) -> str:
    """Build the URL to redirect the browser to for Google's consent screen."""
    settings = get_settings()
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "online",
        "prompt": "select_account",
    }
    return f"{_AUTHORIZATION_ENDPOINT}?{urlencode(params)}"


@retry_with_backoff(
    max_retries=3,
    base_delay=2.0,
    max_delay=30.0,
    jitter=True,
    retryable_exceptions=(ExternalAPIError, httpx.HTTPError),
)
async def exchange_code(
    code: str, code_verifier: str, transport: httpx.AsyncBaseTransport | None = None
) -> str:
    """Exchange an authorization code + PKCE verifier for tokens.

    Args:
        code:          The `code` query param Google redirected back with.
        code_verifier: The verifier matching the `code_challenge` sent to
                       `/authorize` for this same `state`.
        transport:     Optional `httpx.AsyncBaseTransport` override — tests
                       inject `httpx.MockTransport` so no real network call
                       is made, same convention as `MangaDexClient`.

    Returns:
        The raw ID token string (JWT) — the only token this app needs;
        no refresh/access token persistence (no offline access requested).

    Raises:
        ExternalAPIError: Google's token endpoint returned a non-200/HTTP error.
        AuthenticationError: The response has no `id_token` field.
    """
    settings = get_settings()
    async with _google_circuit_breaker:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), transport=transport) as client:
            try:
                response = await client.post(
                    _TOKEN_ENDPOINT,
                    data={
                        "code": code,
                        "client_id": settings.google_client_id,
                        "client_secret": settings.google_client_secret,
                        "redirect_uri": settings.google_redirect_uri,
                        "grant_type": "authorization_code",
                        "code_verifier": code_verifier,
                    },
                )
            except httpx.TimeoutException as exc:
                raise ExternalAPIError("Google token endpoint timed out") from exc
            except httpx.HTTPError as exc:
                raise ExternalAPIError(f"Google token endpoint HTTP error: {exc}") from exc

    if response.status_code >= 400:
        # An authorization code is one-time-use — a 4xx here (bad
        # client_secret, redirect_uri mismatch, expired/reused code, etc.)
        # can never succeed on retry with the *same* code, unlike a
        # transient network blip or Google's own 5xx. Raising
        # AuthenticationError (not ExternalAPIError) routes this through
        # retry.py's existing non-retryable list (rules.md §2.4: "never
        # retry on 4xx except 429") instead of burning ~20s retrying a
        # doomed request and leaving the one-time OAuth `state` consumed
        # by the time a second callback attempt (e.g. a slow-UI retry)
        # comes in — the real, live-caught version of this bug.
        if response.status_code == 429:
            raise RateLimitError(
                "Google token endpoint returned HTTP 429 — backing off",
                status_code=429,
                detail={"body": response.text[:500]},
            )
        if response.status_code >= 500:
            raise ExternalAPIError(
                f"Google token endpoint returned HTTP {response.status_code}",
                status_code=response.status_code,
                detail={"body": response.text[:500]},
            )
        raise AuthenticationError(
            f"Google token endpoint rejected the request: HTTP {response.status_code} "
            f"— {response.text[:500]}"
        )

    body = response.json()
    id_token = body.get("id_token")
    if not id_token:
        raise AuthenticationError("Google token response missing id_token.")
    return str(id_token)


def verify_id_token(id_token: str) -> GoogleIdentity:
    """Verify a Google ID token's signature/claims and extract identity.

    Args:
        id_token: The raw JWT returned by `exchange_code`.

    Returns:
        A :class:`GoogleIdentity`.

    Raises:
        AuthenticationError: Signature invalid, expired, wrong audience/issuer,
                              or missing required claims.
    """
    settings = get_settings()
    try:
        signing_key = _jwks_client.get_signing_key_from_jwt(id_token)
        payload = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.google_client_id,
        )
    except jwt.PyJWTError as exc:
        logger.warning("google_id_token_invalid", error=str(exc))
        raise AuthenticationError(f"Invalid Google ID token: {exc}") from exc

    if payload.get("iss") not in _ACCEPTED_ISSUERS:
        raise AuthenticationError(f"Unexpected ID token issuer: {payload.get('iss')!r}")

    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise AuthenticationError("Google ID token missing 'sub' or 'email' claim.")

    return GoogleIdentity(
        sub=str(sub),
        email=str(email),
        name=payload.get("name"),
        avatar_url=payload.get("picture"),
    )
