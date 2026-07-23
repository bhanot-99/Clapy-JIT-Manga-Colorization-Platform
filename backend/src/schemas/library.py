"""src/schemas/library.py

Purpose: Pydantic I/O schemas for the library router (Phase 8, P8.11).
PRD: F-5.8
Phase: P8
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class LibraryMangaSummary(BaseModel):
    """The subset of `anime_metadata` a library card actually renders."""

    id: str
    title: str
    cover_url: str | None = None
    episode_count: int | None = None


class LibraryEntry(BaseModel):
    """One `reading_status` row, joined to its manga and colorization state."""

    manga: LibraryMangaSummary
    chapter: str
    page: int
    total_pages: int
    colorization_mode: Literal["auto", "manual", "bw"]
    status: Literal["ready", "live", "bw"]
