"""Pydantic I/O schemas — populated in Phase 1+."""

from src.schemas.admin import CachePurgeRequest, CachePurgeResponse, ReindexResponse
from src.schemas.auth import AuthRequest, AuthResponse, AuthUser
from src.schemas.reader import ChapterPage, ChapterPagesResponse
from src.schemas.websocket import PageColorizedEvent

__all__ = [
    "PageColorizedEvent",
    "ReindexResponse",
    "CachePurgeRequest",
    "CachePurgeResponse",
    "AuthRequest",
    "AuthResponse",
    "AuthUser",
    "ChapterPage",
    "ChapterPagesResponse",
]
