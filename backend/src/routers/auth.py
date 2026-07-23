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

         Also implements F-5.11's login-triggered colorization dispatch
         (P8.12): on every successful token issuance, queries the derived
         user's `reading_status` rows and dispatches `colorize_page` at
         high priority (via `PriorityRouter`, same as the reader router)
         for whichever in-progress series aren't already cached at the
         page the reader was on — so Library reflects "Ready" the moment
         they open it, not just the moment they reopen the reader. Runs
         best-effort: any one manga's resolution failure (no real mapping,
         MangaDex hiccup) is logged and skipped, never fails the sign-in
         itself (fail open, Architecture.md principle #5).
PRD: F-5.9, F-5.11
Phase: P8 (prerequisite, P8.12)
"""

from __future__ import annotations

import uuid

import structlog
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.config.security import create_access_token
from src.models.anime_metadata import AnimeMetadata
from src.models.reading_status import ReadingStatus
from src.schemas.auth import AuthRequest, AuthResponse, AuthUser
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import MangaDexClient
from src.services.priority_router import PriorityRouter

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


async def _dispatch_in_progress_series(db: AsyncSession, user_id: str) -> None:
    """Login-triggered colorization dispatch (F-5.11) — see module docstring."""
    stmt = select(ReadingStatus).where(
        ReadingStatus.user_id == user_id, ReadingStatus.current_chapter.isnot(None)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return

    cache = CacheManager()
    priority_router = PriorityRouter()

    for row in rows:
        if row.colorization_mode == "bw":
            continue

        anime_stmt = select(AnimeMetadata).where(AnimeMetadata.external_id == row.manga_id)
        anime = (await db.execute(anime_stmt)).scalar_one_or_none()
        if anime is None:
            continue

        try:
            async with MangaDexClient() as client:
                feed = await client.get_chapter_feed(row.manga_id)
        except (
            Exception
        ) as exc:  # noqa: BLE001 -- one manga's failure must not block sign-in or the rest
            logger.warning(
                "login_dispatch_chapter_feed_failed", manga_id=row.manga_id, error=str(exc)
            )
            continue

        entry = next((c for c in feed if c.chapter_num == row.current_chapter), None)
        if entry is None:
            continue

        page_label = str(row.current_page)
        already_cached = await cache.exists_colorized_page(
            row.manga_id, row.current_chapter, page_label  # type: ignore[arg-type]
        )
        if already_cached:
            continue

        priority_router.dispatch(
            anime_id=str(anime.id),
            manga_id=row.manga_id,
            chapter_id=entry.chapter_id,
            chapter=row.current_chapter,  # type: ignore[arg-type]
            page=page_label,
            page_index=row.current_page,
            reading_status=row,
            requesting_user_id=user_id,
        )

    logger.info("login_dispatch_completed", user_id=user_id, series_checked=len(rows))


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Sign in — mints a JWT for the submitted email, dispatches in-progress series (F-5.11)",
)
async def login(body: AuthRequest, db: AsyncSession = Depends(get_db)) -> AuthResponse:
    """Mint a session token for *body.email* and re-dispatch their in-progress reading."""
    response = _issue(body)
    await _dispatch_in_progress_series(db, response.user.id)
    return response


@router.post(
    "/signup",
    response_model=AuthResponse,
    summary="Sign up — identical to /login (see module docstring)",
)
async def signup(body: AuthRequest, db: AsyncSession = Depends(get_db)) -> AuthResponse:
    """Mint a session token for *body.email* (see module docstring)."""
    response = _issue(body)
    await _dispatch_in_progress_series(db, response.user.id)
    return response
