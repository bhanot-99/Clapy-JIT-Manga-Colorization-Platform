"""src/routers/auth.py

Purpose: Token-issuing sign-in/sign-up (PRD F-5.9). `/ws/reader/{user_id}`
         (P6.4) already validates a real JWT and `apiFetch` (frontend)
         already attaches one — nothing on the backend ever issued one.

         Architecture.md §6's authoritative schema has no `users` table,
         and no password-hashing library is approved (rules.md §3.1). This
         session's explicit decision (asked via AskUserQuestion): mint a
         real JWT keyed on the submitted email, with no persistence and no
         password verification, rather than adding a 6th table + new
         dependency. `user.id` is a deterministic UUID5 of the email, so
         the same person gets the same `reading_status.user_id` across
         logins without a `users` table to look one up in — consistent
         with `reading_status.user_id` already being documented as just
         "an opaque JWT sub string" (models/reading_status.py).

         `/auth/login` and `/auth/signup` are intentionally identical —
         the frontend `AuthForm` already treats sign-in/sign-up as one
         combined flow. Revisit this file first if real accounts
         (persisted users, verified passwords) are ever built.
PRD: F-5.9
Phase: P8 (prerequisite)
"""

from __future__ import annotations

import uuid

import structlog
from fastapi import APIRouter

from src.config.security import create_access_token
from src.schemas.auth import AuthRequest, AuthResponse, AuthUser

logger = structlog.get_logger()

router = APIRouter(prefix="/auth", tags=["auth"])

# Fixed namespace so the same email always derives the same UUID5 across
# process restarts — arbitrary but stable, matching uuid.NAMESPACE_* usage.
_USER_ID_NAMESPACE = uuid.UUID("6f2a9e2e-6b0a-4c1a-9c1a-9b6b6a6a6a6a")


def _derive_user_id(email: str) -> str:
    """Deterministic per-email user id — see module docstring."""
    return str(uuid.uuid5(_USER_ID_NAMESPACE, email.strip().lower()))


def _issue(body: AuthRequest) -> AuthResponse:
    user_id = _derive_user_id(body.email)
    token = create_access_token(user_id=user_id, extra_claims={"email": body.email})
    logger.info("auth_token_issued", user_id=user_id)
    return AuthResponse(user=AuthUser(id=user_id, email=body.email), token=token)


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Sign in — mints a JWT for the submitted email",
)
async def login(body: AuthRequest) -> AuthResponse:
    """Mint a session token for *body.email* (see module docstring)."""
    return _issue(body)


@router.post(
    "/signup",
    response_model=AuthResponse,
    summary="Sign up — identical to /login (see module docstring)",
)
async def signup(body: AuthRequest) -> AuthResponse:
    """Mint a session token for *body.email* (see module docstring)."""
    return _issue(body)
