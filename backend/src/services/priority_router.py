"""src/services/priority_router.py

Purpose: PriorityRouter — decides which Celery queue a colorize_page
         dispatch should land on by examining a reading-progress hint, per
         PRD F-3.6. This is the piece that's actually missing once P5.1-P5.4
         landed: colorize_page's own default route is "high" and
         enqueue_lookahead_chapter always forces "low" for its own
         page fan-out, but neither answers "given an arbitrary
         colorize-this-page request, is it the chapter the user currently
         has open (high) or something else entirely (low)?" — that's what
         a caller (a future reader endpoint/WS handler, Phase 8) needs
         before it calls ``colorize_page.apply_async(...)`` directly for a
         page outside the lookahead fan-out.

         Deliberately not implemented as HTTP middleware (the
         `src/middleware/` package, per CLAUDE.md's canonical structure, is
         reserved for cross-cutting request concerns like auth/rate-limit/
         request-id) — this is a business-logic decision keyed off
         ``reading_status``, so it lives in `services/` alongside
         `lookahead_engine.py`, which makes the same kind of decision for a
         different question (which chapters to pre-enqueue, vs. which
         queue one specific page belongs on).
PRD: F-3.6
Phase: P5.5, P6.10 (propagates the current request_id onto the dispatched
       task's Celery message headers for cross-process log correlation)
"""

from __future__ import annotations

from typing import Any

import structlog

from src.celery_app.tasks.colorization import colorize_page
from src.models.reading_status import ReadingStatus
from src.utils.correlation import dispatch_headers

logger = structlog.get_logger()

_HIGH_QUEUE = "high"
_LOW_QUEUE = "low"


class PriorityRouter:
    """Resolves the Celery queue for a single page colorization request."""

    def __init__(self) -> None:
        self._log = logger.bind(service="PriorityRouter")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def resolve_queue(current_chapter: str | None, target_chapter: str) -> str:
        """Decide "high" or "low" for one chapter, given the reader's progress.

        Args:
            current_chapter: The reader's ``reading_status.current_chapter``
                              hint, or ``None`` if this manga has never been
                              opened by this reader before.
            target_chapter:   The chapter being requested for colorization.

        Returns:
            ``"high"`` if *target_chapter* is the reader's current chapter
            (or there is no prior reading history — a first open is always
            high priority), otherwise ``"low"`` (some other chapter, e.g. a
            manual jump ahead/back that isn't already covered by the
            lookahead window).
        """
        if current_chapter is None or target_chapter == current_chapter:
            return _HIGH_QUEUE
        return _LOW_QUEUE

    def dispatch(
        self,
        *,
        anime_id: str,
        manga_id: str,
        chapter_id: str,
        chapter: str,
        page: str,
        page_index: int,
        reading_status: ReadingStatus,
        requesting_user_id: str | None = None,
    ) -> Any:
        """Resolve the queue from *reading_status* and dispatch ``colorize_page``.

        Args:
            anime_id:        UUID string of the anime series (FK to anime_dna).
            manga_id:        MangaDex manga UUID.
            chapter_id:      MangaDex chapter UUID.
            chapter:         Human-readable chapter label being requested.
            page:            Human-readable page label being requested.
            page_index:      0-based page index within the chapter.
            reading_status:   The reader's current progress row.
            requesting_user_id: Passed straight through to ``colorize_page``
                              so a successful colorization publishes a live
                              WebSocket push to this user (P8's Redis
                              Pub/Sub bridge). ``None`` for callers with no
                              live viewer to notify (e.g. future lookahead
                              call sites reusing this method).

        Returns:
            The Celery ``AsyncResult`` from ``colorize_page.apply_async``.
        """
        queue = self.resolve_queue(reading_status.current_chapter, chapter)
        self._log.info(
            "priority_routed",
            anime_id=anime_id,
            manga_id=manga_id,
            chapter=chapter,
            page=page,
            queue=queue,
        )
        return colorize_page.apply_async(
            kwargs={
                "anime_id": anime_id,
                "manga_id": manga_id,
                "chapter_id": chapter_id,
                "chapter": chapter,
                "page": page,
                "page_index": page_index,
                "requesting_user_id": requesting_user_id,
            },
            queue=queue,
            headers=dispatch_headers(),
        )
