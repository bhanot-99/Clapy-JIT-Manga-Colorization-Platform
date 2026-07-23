"""ORM model — users table.

Real accounts, backing Google Sign-In (F-5.12, Phase 9). Replaces the
Phase 8 no-persistence approach (`reading_status.user_id` as an opaque
JWT `sub` derived from an email hash) — this is the first auth mechanism
in this codebase that's actually justified persisting an identity for.

Phase 9 P9.1.
"""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per Google account that has ever signed in.

    Columns
    -------
    id          UUID PK — this is what `reading_status.user_id` and every
                JWT's `sub` claim now refer to (see routers/auth.py).
    google_sub  Google's own stable subject identifier for this account
                (the ID token's `sub` claim) — unique, the natural lookup key.
    email       Google account email. Unique (one row per Google account).
    name        Display name from the ID token, if Google provided one.
    avatar_url  Profile picture URL from the ID token, if Google provided one.
    created_at / updated_at  auto
    """

    __tablename__ = "users"

    google_sub: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    def __repr__(self) -> str:
        return f"<User id={self.id!s:.8} email={self.email!r}>"
