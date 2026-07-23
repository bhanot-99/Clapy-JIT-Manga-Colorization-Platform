"""src/schemas/reader.py

Purpose: Pydantic I/O schemas for the reader router (Phase 8 prerequisite).
PRD: F-5.1, F-5.2, F-5.3
Phase: P8 (prerequisite for P8.1-P8.5)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChapterPage(BaseModel):
    """One page's state within a chapter-open response."""

    index: int = Field(..., ge=0)
    status: Literal["colorizing", "colorized"]
    bw_url: str
    colorized_url: str | None = None


class ChapterPagesResponse(BaseModel):
    """Response for ``GET /manga/{anime_id}/chapter/{chapter}``."""

    chapter_id: str
    pages: list[ChapterPage]
