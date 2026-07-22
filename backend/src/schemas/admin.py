"""src/schemas/admin.py

Purpose: Pydantic I/O schemas for the admin router (P6.14).
PRD: F-1.11, F-4.1
Phase: P6.14
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReindexResponse(BaseModel):
    """Response for ``POST /admin/reindex/{anime_id}``."""

    anime_id: str
    celery_task_id: str
    manifest_path: str


class CachePurgeRequest(BaseModel):
    """Request body for ``POST /admin/cache/purge``."""

    manga_id: str = Field(..., description="MangaDex manga UUID to purge.")
    chapter: str | None = Field(
        default=None,
        description="Limit the purge to one chapter's pages. Omit to purge the whole manga.",
    )


class CachePurgeResponse(BaseModel):
    """Response for ``POST /admin/cache/purge``."""

    manga_id: str
    chapter: str | None
    deleted: int
