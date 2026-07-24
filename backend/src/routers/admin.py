"""src/routers/admin.py

Purpose: Admin operations router (phases.md P6.14) — manual DNA
         re-extraction trigger and colorized-page cache purge. Every route
         requires `require_authenticated` (P6.12) — the first real caller
         for that dependency, closing the "built ahead of its caller" gap
         flagged when it was added.

         `/admin/reindex/{anime_id}`: phases.md names this path parameter
         `manga_id`, written before the anime_id/manga_id split was
         clarified in Phase 4/5 (see `colorization.py`'s "four distinct
         identifiers" note). There is no schema linking a MangaDex
         manga_id to an anime_id today (`anime_metadata` has no manga_id
         column) — DNA re-extraction is keyed by anime_id, so that's what
         this route actually accepts, named accordingly rather than
         silently mismatched.

         `/admin/cache/purge`: only purges `CacheManager`'s colorized-page
         domain, not `BWProxyCache` — the B&W proxy caches immutable
         MangaDex source pages, unaffected by a DNA/LoRA change, so
         purging it here would be pointless churn (rules.md B14).
PRD: F-1.11, F-4.1, F-4.9
Phase: P6.14
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, Request

from src.celery_app.tasks.dna_extraction import extract_dna_batch
from src.config.security import require_authenticated
from src.config.settings import get_settings
from src.middleware.rate_limit import limiter, user_or_ip_key
from src.schemas.admin import CachePurgeRequest, CachePurgeResponse, ReindexResponse
from src.services.cache_manager import CacheManager

logger = structlog.get_logger()

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post(
    "/reindex/{anime_id}",
    response_model=ReindexResponse,
    summary="Force a fresh DNA re-extraction for one anime",
    description=(
        "Dispatches extract_dna_batch on the 'extraction' queue outside the "
        "normal daily cron cycle (dispatch_daily_dna_extractions, P3.9), using "
        "the same <dna_manifest_dir>/<anime_id>/manifest.json convention. "
        "Requires a Bearer JWT or X-API-Key."
    ),
)
@limiter.limit(get_settings().rate_limit_per_user, key_func=user_or_ip_key, override_defaults=False)
async def reindex(
    request: Request,
    anime_id: str,
    caller: str = Depends(require_authenticated),
) -> ReindexResponse:
    """Trigger an out-of-cycle DNA re-extraction for *anime_id*.

    Args:
        request:  Injected by slowapi's per-user rate-limit decorator (P10.7).
        anime_id: UUID string of the anime series (``anime_metadata.id``).
        caller:   Identity resolved by :func:`require_authenticated`
                  (a JWT ``sub`` or the literal ``"api-key"``).

    Returns:
        A :class:`ReindexResponse` with the dispatched Celery task ID.
    """
    settings = get_settings()
    manifest_path = f"{settings.dna_manifest_dir}/{anime_id}/manifest.json"
    log = logger.bind(service="admin_reindex", anime_id=anime_id, caller=caller)
    log.info("admin_reindex_requested", manifest_path=manifest_path)

    result = extract_dna_batch.apply_async(
        kwargs={"anime_id": anime_id, "manifest_path": manifest_path},
        queue="extraction",
    )

    log.info("admin_reindex_dispatched", celery_task_id=result.id)
    return ReindexResponse(
        anime_id=anime_id,
        celery_task_id=result.id,
        manifest_path=manifest_path,
    )


@router.post(
    "/cache/purge",
    response_model=CachePurgeResponse,
    summary="Purge cached colorized pages for a manga (optionally one chapter)",
    description=(
        "Bulk-deletes CacheManager's color:{manga_id}:{chapter}:{page} keys via "
        "a non-blocking Redis SCAN. Does not touch the B&W proxy cache. "
        "Requires a Bearer JWT or X-API-Key."
    ),
)
@limiter.limit(get_settings().rate_limit_per_user, key_func=user_or_ip_key, override_defaults=False)
async def purge_cache(
    request: Request,
    body: CachePurgeRequest,
    caller: str = Depends(require_authenticated),
) -> CachePurgeResponse:
    """Purge cached colorized pages for a manga, optionally scoped to one chapter.

    Args:
        request: Injected by slowapi's per-user rate-limit decorator (P10.7).
        body:   The manga (and optional chapter) to purge.
        caller: Identity resolved by :func:`require_authenticated`.

    Returns:
        A :class:`CachePurgeResponse` with the number of keys deleted.
    """
    log = logger.bind(
        service="admin_cache_purge",
        manga_id=body.manga_id,
        chapter=body.chapter,
        caller=caller,
    )
    log.info("admin_cache_purge_requested")

    deleted = await CacheManager().purge_manga(body.manga_id, body.chapter)

    log.info("admin_cache_purge_completed", deleted=deleted)
    return CachePurgeResponse(manga_id=body.manga_id, chapter=body.chapter, deleted=deleted)
