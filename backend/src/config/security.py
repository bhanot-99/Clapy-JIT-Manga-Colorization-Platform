"""Authentication helpers — JWT tokens and API key verification.

Phase 1 P1.5.

Provides:
  - ``create_access_token()``  — sign a JWT for a user.
  - ``decode_access_token()``  — verify + decode a JWT; raises on failure.
  - ``verify_api_key()``       — compare a bearer API key against settings.
  - ``get_current_user_id()``  — FastAPI dependency: extracts user_id from JWT.
  - ``require_api_key()``      — FastAPI dependency: validates static API key.
  - ``allow_signed_url_or_jwt()`` — FastAPI dependency (experimental, branch
    `experiment/backend`): accepts EITHER an HMAC-signed expiring URL OR a
    Bearer JWT. Used by the page-bytes route so a native ``<img src>`` can
    load it without headers. See ``src/utils/signed_url.py``.
  - ``require_authenticated()`` — FastAPI dependency (P6.12): accepts EITHER
    a valid JWT OR a valid API key — the "all endpoints behind auth" (F-4.9)
    dependency future routers attach via
    ``Depends(require_authenticated)``. Not yet applied to any router: the
    only real routes today are ``/health/*`` (must stay open for k8s
    probes — see ``@limiter.exempt`` there for the analogous rate-limit
    carve-out), ``/ws/reader/{user_id}`` (its own query-string JWT auth,
    P6.4 — a different transport, doesn't fit this header-based
    dependency), and ``/`` / ``/metrics`` (meta/ops endpoints). Same
    "built ahead of its caller" situation as `PriorityRouter`/
    `LookaheadEngine`/`ConnectionManager` before their real callers exist.

Auth scheme (Phase 6 will harden this with refresh tokens + revocation):
  - JWT HS256 signed with ``settings.jwt_secret``.
  - Standard claims: sub (user_id str), exp, iat.
  - Header: ``Authorization: Bearer <token>``

Static API key:
  - Used for service-to-service calls (Celery → API, admin scripts).
  - Header: ``X-API-Key: <key>``
"""

from __future__ import annotations

import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from src.config.settings import get_settings
from src.utils.exceptions import AuthenticationError
from src.utils.signed_url import is_signed, verify_signed_url

logger = logging.getLogger(__name__)

_settings = get_settings()

# ── FastAPI security schemes ───────────────────────────────────────────────────
_bearer_scheme = HTTPBearer(auto_error=False)
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# ── JWT helpers ───────────────────────────────────────────────────────────────


def create_access_token(
    user_id: str,
    extra_claims: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token.

    Args:
        user_id:      The subject claim (``sub``) — usually a UUID string.
        extra_claims: Additional payload fields (e.g. ``{"role": "admin"}``).
        expires_delta: Override the default expiry from settings.

    Returns:
        Compact JWT string.
    """
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=_settings.jwt_expiry_minutes)

    payload: dict[str, Any] = {
        "sub": user_id,
        "iat": now,
        "exp": now + delta,
    }
    if extra_claims:
        payload.update(extra_claims)

    token: str = jwt.encode(
        payload,
        _settings.jwt_secret,
        algorithm=_settings.jwt_algorithm,
    )
    return token


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT access token.

    Args:
        token: Compact JWT string.

    Returns:
        Decoded payload dict.

    Raises:
        HTTPException 401 — expired, invalid signature, or malformed.
    """
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            _settings.jwt_secret,
            algorithms=[_settings.jwt_algorithm],
        )
        return payload
    except jwt.ExpiredSignatureError as exc:
        logger.warning("jwt_expired")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.PyJWTError as exc:
        logger.warning("jwt_invalid", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


# ── API key helpers ────────────────────────────────────────────────────────────


def verify_api_key(key: str) -> bool:
    """Constant-time comparison of a submitted key against the configured key.

    Uses ``hmac.compare_digest`` to prevent timing attacks.
    """
    expected = _settings.api_key.encode()
    received = key.encode()
    return hmac.compare_digest(expected, received)


# ── FastAPI dependencies ───────────────────────────────────────────────────────


async def get_current_user_id(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(_bearer_scheme),
    ],
) -> str:
    """FastAPI dependency — extract user_id from a Bearer JWT.

    Usage::

        @router.get("/me")
        async def me(user_id: str = Depends(get_current_user_id)):
            ...

    Raises:
        HTTPException 401 — missing or invalid token.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials missing.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    user_id: str | None = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token payload missing 'sub' claim.",
        )
    return user_id


async def get_current_user_id_optional(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(_bearer_scheme),
    ],
) -> str | None:
    """FastAPI dependency — like `get_current_user_id`, but never raises.

    Usage: public endpoints that personalize their response when a valid
    caller happens to be signed in (Phase 9's manga detail endpoint —
    viewable by anyone, but only upserts a Library row for a real user).

    Returns:
        The JWT `sub` claim if a valid bearer token was presented,
        otherwise ``None`` (missing token, malformed token, expired token,
        or a token with no `sub` claim are all treated the same — "not
        signed in" rather than an error, since this dependency's whole
        point is to make auth optional).
    """
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_access_token(credentials.credentials)
    except HTTPException:
        return None
    user_id: str | None = payload.get("sub")
    return user_id


async def allow_signed_url_or_jwt(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(_bearer_scheme),
    ],
) -> None:
    """FastAPI dependency — accept EITHER a signed URL OR a Bearer JWT.

    The experimental page-bytes gate (branch `experiment/backend`, Step A of
    `streaming_technique.md`). A signed URL carries its own authorization in
    the query string, so a native ``<img src>`` — which cannot send headers —
    can load the route directly; see `src/utils/signed_url.py` for why that
    matters and what it trades away.

    Both paths stay live on purpose. Requests arriving with a `sig` param are
    verified as signed URLs; everything else falls through to the original
    header check, so the pre-experiment behaviour remains measurable against
    the new one on a single running backend.

    Returns `None` rather than a user id: a signed URL is deliberately not
    user-bound, so there is no caller identity to report for that path, and
    no route should come to depend on one here.

    Raises:
        HTTPException 401 — bad/expired signature, or missing/invalid token.
    """
    if is_signed(request.query_params):
        # Signatures are minted over the *app-relative* path (the router
        # builds it from its own route params), so strip any mount prefix
        # the ASGI server reports before comparing — otherwise the same URL
        # would verify when served directly and fail behind a proxy that
        # sets root_path.
        path = request.url.path
        root_path = request.scope.get("root_path", "")
        if root_path and path.startswith(root_path):
            path = path[len(root_path) :] or "/"
        try:
            verify_signed_url(path, request.query_params)
        except AuthenticationError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        return

    await get_current_user_id(credentials)


async def require_api_key(
    key: Annotated[str | None, Security(_api_key_header)],
) -> None:
    """FastAPI dependency — validate the X-API-Key header.

    Usage::

        @router.post("/admin/reindex")
        async def reindex(_: None = Depends(require_api_key)):
            ...

    Raises:
        HTTPException 403 — missing or wrong key.
    """
    if key is None or not verify_api_key(key):
        logger.warning("api_key_rejected")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing API key.",
        )


async def require_authenticated(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(_bearer_scheme),
    ],
    api_key: Annotated[str | None, Security(_api_key_header)],
) -> str:
    """FastAPI dependency — accept EITHER a valid JWT bearer token OR a
    valid X-API-Key header (PRD F-4.9: "All endpoints behind auth").

    A user-facing request typically carries a JWT (``sub`` = user_id); a
    service-to-service call (e.g. an admin script, another internal
    process) typically carries the static API key instead. Both are
    accepted here so a single dependency covers both call shapes without
    every router having to know which kind of caller it expects.

    Usage::

        @router.post("/admin/cache/purge")
        async def purge(caller: str = Depends(require_authenticated)):
            ...

    Returns:
        The JWT's ``sub`` claim if authenticated via bearer token,
        otherwise the literal string ``"api-key"`` (there is no per-key
        identity to return — the static key is shared, not per-caller).

    Raises:
        HTTPException 401: Neither a valid JWT nor a valid API key was
                           presented.
    """
    if credentials is not None and credentials.credentials:
        payload = decode_access_token(credentials.credentials)
        user_id: str | None = payload.get("sub")
        if user_id:
            return user_id

    if api_key is not None and verify_api_key(api_key):
        return "api-key"

    logger.warning("request_unauthenticated")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid Bearer token or X-API-Key is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
