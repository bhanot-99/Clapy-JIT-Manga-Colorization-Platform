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
    bw_direct_url: str | None = Field(
        default=None,
        description="MangaDex @Home CDN URL for this page's B&W bytes — fetch "
        "this first and fall back to `bw_url` on any error. Lets the reader "
        "skip this origin entirely for B&W pages (experimental Step C). `None` "
        "when @Home resolution failed or direct URLs are disabled; `bw_url` "
        "alone is always sufficient.",
    )
    colorized_url: str | None = None


class ChapterPagesResponse(BaseModel):
    """Response for ``GET /manga/{anime_id}/chapter/{chapter}``."""

    chapter_id: str
    pages: list[ChapterPage]
    prev_chapter: str | None = Field(
        default=None, description="Adjacent chapter label, for prev-chapter navigation."
    )
    next_chapter: str | None = Field(
        default=None, description="Adjacent chapter label, for next-chapter navigation."
    )
    next_chapter_ready: bool = Field(
        default=False,
        description="True once every page of `next_chapter` is already colorized and cached.",
    )


class ReadingProgress(BaseModel):
    """Response for ``GET /manga/{anime_id}/progress`` — `None` fields mean no saved progress yet."""

    chapter: str | None = None
    page: int | None = None
    colorization_mode: Literal["auto", "manual", "bw"] = "auto"


class ReadingProgressUpdate(BaseModel):
    """Request body for ``PATCH /manga/{anime_id}/progress``."""

    chapter: str
    page: int = Field(..., ge=0)
    colorization_mode: Literal["auto", "manual", "bw"] | None = Field(
        default=None,
        description="Omit to leave the reader's existing preference untouched.",
    )
