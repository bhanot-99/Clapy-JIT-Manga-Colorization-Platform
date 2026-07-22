"""src/schemas/websocket.py

Purpose: Pydantic schema for the `page_colorized` WebSocket push event
         (PRD F-4.3) — the JSON contract the reader frontend consumes when
         a colorization task completes and pushes over
         `/ws/reader/{user_id}` (P6.4, via `ConnectionManager`, P6.3).
PRD: F-4.3
Phase: P6.5
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PageColorizedEvent(BaseModel):
    """`page_colorized` WebSocket event payload.

    Attributes:
        event:                Discriminant literal, always `"page_colorized"`.
        manga_id:              MangaDex manga UUID.
        chapter:               Human-readable chapter label.
        page:                  Human-readable page label.
        image_url:             CDN URL or base64 data URL for the colorized WebP.
        ttl_remaining_hours:    Hours remaining before the Redis cache entry
                               expires — informs client-side prefetch decisions.
        next_page_eta_ms:       Estimated milliseconds until the next page in
                               this chapter finishes colorizing, or `None` if
                               this was the chapter's last page or the ETA is
                               unknown.
    """

    event: Literal["page_colorized"] = "page_colorized"
    manga_id: str
    chapter: str
    page: str
    image_url: str
    ttl_remaining_hours: float = Field(ge=0.0)
    next_page_eta_ms: int | None = Field(default=None, ge=0)
