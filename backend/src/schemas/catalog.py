"""src/schemas/catalog.py

Purpose: Pydantic I/O schemas for the real Browse/detail catalog router
         (Phase 9, P9.6/P9.7/P9.8).
PRD: F-5.6, F-5.13
Phase: P9
"""

from __future__ import annotations

from pydantic import BaseModel


class MangaSummary(BaseModel):
    """One manga as Browse renders it — a real MangaDex catalog entry.

    ``id`` is the MangaDex external id, not a local `anime_metadata.id` —
    Browse listing needs no local row to exist (P9.6).
    """

    id: str
    title: str
    synopsis: str | None = None
    status: str
    cover_url: str | None = None
    mal_id: int | None = None
    chapter_count: int | None = None


class MangaDetailResponse(MangaSummary):
    """Manga detail page response — adds the internal `anime_metadata.id`
    that `/read/[anime_id]/[chapter]` and every reading/library route
    actually key on (get-or-created on first view, P9.8)."""

    anime_id: str
    plan_to_read_added: bool = False
    first_chapter: str | None = None
