"""src/routers/auth.py

Purpose: Google Sign-In (OAuth 2.0 + OIDC, Authorization Code + PKCE,
         backend-mediated — F-5.12, ADR-0015). Replaces Phase 8's
         no-persistence, email-only `/auth/login`+`/auth/signup` (there is
         now a real `users` table — see `models/users.py` — to upsert
         against, which is what justified moving off that placeholder).

         Flow:
           1. `GET /auth/google/login` — generate a PKCE pair + `state`,
              stash `state -> code_verifier` in Redis, redirect the
              browser to Google's consent screen.
           2. `GET /auth/google/callback` — Google redirects back here
              with `?code&state`. Consume the stashed verifier, exchange
              the code, verify the ID token against Google's JWKS, upsert
              `users` by `google_sub`, mint this app's existing JWT format
              off the real user id, then redirect to the frontend with the
              token in the query string (the frontend's `/auth/callback`
              page picks it up and stores it — same handoff shape a
              redirect-based OAuth flow with no shared cookie domain
              between :3000/:8000 needs).

         Still implements F-5.11's login-triggered colorization dispatch
         (P8.12, unchanged from Phase 8 other than now being called with a
         real `users.id` instead of an email-hash placeholder): on every
         successful sign-in, queries the user's `reading_status` rows and
         dispatches `colorize_page` at high priority for in-progress,
         non-bw, not-yet-cached series. Best-effort — one manga's failure
         never fails the sign-in itself (fail open, Architecture.md #5).
PRD: F-5.12, F-5.11
Phase: P9 (P9.2, P9.3)
"""

from __future__ import annotations

from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.config.redis import get_redis
from src.config.security import create_access_token
from src.config.settings import get_settings
from src.models.anime_metadata import AnimeMetadata
from src.models.reading_status import ReadingStatus
from src.models.users import User
from src.services import google_oauth_client as google
from src.services.cache_manager import CacheManager
from src.services.mangadex_client import MangaDexClient
from src.services.priority_router import PriorityRouter
from src.utils.exceptions import AuthenticationError, ExternalAPIError, ValidationError

logger = structlog.get_logger()

router = APIRouter(prefix="/auth", tags=["auth"])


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


async def _upsert_user(db: AsyncSession, identity: google.GoogleIdentity) -> User:
    """Insert-or-update the `users` row for a verified Google identity.

    Email/name/avatar are refreshed on every login in case they changed on
    the Google account since the last sign-in; `google_sub` never changes
    once assigned, so it's the stable lookup key.
    """
    stmt = select(User).where(User.google_sub == identity.sub)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is not None:
        user.email = identity.email
        user.name = identity.name
        user.avatar_url = identity.avatar_url
        await db.commit()
        await db.refresh(user)
        return user

    user = User(
        google_sub=identity.sub,
        email=identity.email,
        name=identity.name,
        avatar_url=identity.avatar_url,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.get(
    "/google/login",
    summary="Redirect to Google's OAuth consent screen (Authorization Code + PKCE)",
)
async def google_login(redis: Redis = Depends(get_redis)) -> RedirectResponse:
    """Generate a PKCE pair + CSRF `state`, stash the verifier, redirect to Google."""
    pkce = google.generate_pkce_pair()
    await google.store_code_verifier(redis, pkce.state, pkce.code_verifier)
    url = google.build_authorization_url(pkce.state, pkce.code_challenge)
    logger.info("google_oauth_login_started")
    return RedirectResponse(url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get(
    "/google/callback",
    summary="Google's redirect target — exchanges the code, mints a session, redirects to the frontend",
)
async def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Complete the OAuth round-trip and hand a session token to the frontend.

    Raises:
        HTTPException 400: Google reported an error, or `code`/`state` is
                            missing/invalid/expired/already used.
        HTTPException 401: The ID token failed signature/claim verification.
    """
    settings = get_settings()
    if error is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Google OAuth error: {error}"
        )
    if not code or not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Missing 'code' or 'state'."
        )

    try:
        code_verifier = await google.consume_code_verifier(redis, state)
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc

    try:
        id_token = await google.exchange_code(code, code_verifier)
        identity = google.verify_id_token(id_token)
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=exc.message) from exc
    except ExternalAPIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message) from exc

    user = await _upsert_user(db, identity)
    token = create_access_token(user_id=str(user.id), extra_claims={"email": user.email})
    logger.info("google_oauth_login_completed", user_id=str(user.id))

    await _dispatch_in_progress_series(db, str(user.id))

    query = urlencode(
        {
            "token": token,
            "id": str(user.id),
            "email": user.email,
            "name": user.name or "",
            "avatar_url": user.avatar_url or "",
        }
    )
    return RedirectResponse(
        f"{settings.frontend_base_url}/auth/callback?{query}",
        status_code=status.HTTP_302_FOUND,
    )
