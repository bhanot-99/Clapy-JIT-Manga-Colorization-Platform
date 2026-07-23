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
    """One `reading_status` row, joined to its manga and colorization state.

    ``chapter``/``page``/``total_pages`` are ``None`` for a "plan to read"
    row (P9.9) — the caller viewed the manga's detail page (F-5.13) but
    hasn't opened a chapter yet, so there's no chapter feed to check
    colorization status against.
    """

    manga: LibraryMangaSummary
    chapter: str | None
    page: int | None
    total_pages: int | None
    colorization_mode: Literal["auto", "manual", "bw"]
    status: Literal["ready", "live", "bw", "plan_to_read"]
