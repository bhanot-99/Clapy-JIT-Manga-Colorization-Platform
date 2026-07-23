"""src/schemas/auth.py

Purpose: Pydantic I/O schemas for the token-issuing auth router (Phase 8).
         See `routers/auth.py`'s module docstring for why this mints a JWT
         with no persistence rather than adding a `users` table.
PRD: F-5.9
Phase: P8 (prerequisite)
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class AuthRequest(BaseModel):
    """Request body for ``POST /auth/login`` and ``POST /auth/signup``.

    ``email`` is a plain ``str``, not Pydantic's ``EmailStr`` — that type
    requires the ``email-validator`` package, a new dependency this session's
    no-persistence auth approach doesn't need (A8: no new deps without
    explicit sign-off). Presence is still enforced via ``min_length``.
    """

    email: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class AuthUser(BaseModel):
    """The signed-in principal returned alongside a token."""

    id: str
    email: str


class AuthResponse(BaseModel):
    """Response for ``POST /auth/login`` and ``POST /auth/signup``."""

    user: AuthUser
    token: str
