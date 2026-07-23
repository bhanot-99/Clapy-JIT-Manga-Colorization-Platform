"""src/schemas/auth.py

Purpose: Pydantic I/O schemas for the Google Sign-In auth router (Phase 9).
         Replaces the earlier no-persistence, email-only auth schemas —
         see `routers/auth.py`'s module docstring.
PRD: F-5.12
Phase: P9
"""

from __future__ import annotations

from pydantic import BaseModel


class AuthUser(BaseModel):
    """The signed-in principal returned alongside a token."""

    id: str
    email: str
    name: str | None = None
    avatar_url: str | None = None


class AuthResponse(BaseModel):
    """Response shape for the (now-internal, redirect-driven) auth flow."""

    user: AuthUser
    token: str
