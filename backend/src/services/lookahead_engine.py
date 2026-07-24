"""src/services/lookahead_engine.py

Purpose: LookaheadEngine — decides *whether* and *for which chapters* to
         trigger pre-colorization when a user opens a chapter, per PRD
         F-3.4 ("On chapter open, auto-enqueue next 1-5 chapters at low
         priority"). The actual enqueuing is delegated to the
         ``enqueue_lookahead_chapter`` Celery task (P5.3,
         ``src/celery_app/tasks/lookahead.py``) — this class only builds
         the plan and applies two guards before dispatching:

           1. Respect the reader's own preference: a ``reading_status`` row
              with ``colorization_mode == "bw"`` means this user opted out
              of colorization entirely, so nothing is triggered for them.
           2. Avoid redundant work: since colorized pages are cached
              globally (not per-user), a chapter already dispatched
              (``started``/``success`` in ``celery_jobs``) for
              ``enqueue_lookahead_chapter`` is skipped rather than
              re-queued every time any user happens to open the
              preceding chapter.

         Callers (a future WS/reader endpoint, Phase 8) are expected to
         already know the anime's DNA-bearing ``anime_id``, the reading
         user's ``reading_status`` row, and the list of chapters that
         exist after the current one (with each chapter's MangaDex
         ``chapter_id`` and page count) — resolving *that* list requires a
         MangaDex chapter-feed call this codebase doesn't have a client
         for yet, so it's intentionally left as a caller-supplied input
         rather than invented here (rules.md B14 — no scope expansion).
PRD: F-3.4
Phase: P5.4
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.celery_app.tasks.lookahead import enqueue_lookahead_chapter
from src.config.settings import get_settings
from src.models.celery_jobs import CeleryJob
from src.models.reading_status import ReadingStatus

logger = structlog.get_logger()

_LOOKAHEAD_TASK_NAME = "src.celery_app.tasks.lookahead.enqueue_lookahead_chapter"
_IN_FLIGHT_STATUSES = ("started", "success")


@dataclass(frozen=True)
class UpcomingChapter:
    """One chapter that could be a lookahead candidate.

    Attributes:
        chapter_id:  MangaDex chapter UUID.
        chapter_num: Numeric chapter number, used for ordering/comparison.
        page_count:  Total number of pages in this chapter.
    """

    chapter_id: str
    chapter_num: int
    page_count: int


@dataclass(frozen=True)
class LookaheadTriggerResult:
    """Outcome of one :meth:`LookaheadEngine.trigger` call.

    Attributes:
        dispatched:       Chapter numbers for which ``enqueue_lookahead_chapter``
                          was actually dispatched.
        skipped_in_flight: Chapter numbers skipped because a matching
                          dispatch already existed (started or succeeded).
        skipped_bw_mode:  True if nothing was dispatched because the
                          reader's ``colorization_mode`` is ``"bw"``.
    """

    dispatched: list[int]
    skipped_in_flight: list[int]
    skipped_bw_mode: bool


class LookaheadEngine:
    """Decides which upcoming chapters to pre-colorize, then dispatches them.

    Args:
        chapter_count: How many chapters ahead to consider. Defaults to
                       ``settings.lookahead_chapter_count`` (5).

    Example::

        engine = LookaheadEngine()
        result = await engine.trigger(
            db,
            anime_id="...",
            manga_id=reading_status.manga_id,
            reading_status=reading_status,
            current_chapter_num=5,
            available_chapters=[UpcomingChapter("uuid-6", 6, 20), ...],
        )
    """

    def __init__(self, chapter_count: int | None = None) -> None:
        settings = get_settings()
        self._chapter_count = (
            chapter_count if chapter_count is not None else settings.lookahead_chapter_count
        )
        self._log = logger.bind(service="LookaheadEngine")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build_plan(
        self,
        current_chapter_num: int,
        available_chapters: Sequence[UpcomingChapter],
    ) -> list[UpcomingChapter]:
        """Select up to ``chapter_count`` chapters strictly after the current one.

        Args:
            current_chapter_num: The chapter number the user just opened.
            available_chapters:  All chapters known to exist for this manga.

        Returns:
            Up to ``chapter_count`` chapters after *current_chapter_num*,
            ordered ascending by chapter number (i.e. N+1 first).
        """
        upcoming = sorted(
            (ch for ch in available_chapters if ch.chapter_num > current_chapter_num),
            key=lambda ch: ch.chapter_num,
        )
        return upcoming[: self._chapter_count]

    async def trigger(
        self,
        db: AsyncSession,
        *,
        anime_id: str,
        manga_id: str,
        reading_status: ReadingStatus,
        current_chapter_num: int,
        available_chapters: Sequence[UpcomingChapter],
    ) -> LookaheadTriggerResult:
        """Build the lookahead plan and dispatch it, applying both guards.

        Args:
            db:                   Active async DB session, used for the
                                  in-flight dedup check only (read-only).
            anime_id:              UUID string of the anime series (FK to anime_dna).
            manga_id:              MangaDex manga UUID.
            reading_status:        The reader's current progress row — its
                                  ``colorization_mode`` gates whether anything
                                  is dispatched at all.
            current_chapter_num:   The chapter number the user just opened.
            available_chapters:    All chapters known to exist for this manga.

        Returns:
            A :class:`LookaheadTriggerResult` describing what was (and
            wasn't) dispatched.
        """
        log = self._log.bind(
            anime_id=anime_id, manga_id=manga_id, current_chapter_num=current_chapter_num
        )

        if reading_status.colorization_mode == "bw":
            log.info("lookahead_skipped_bw_mode")
            return LookaheadTriggerResult(dispatched=[], skipped_in_flight=[], skipped_bw_mode=True)

        plan = self.build_plan(current_chapter_num, available_chapters)
        dispatched: list[int] = []
        skipped_in_flight: list[int] = []

        for chapter in plan:
            if await self._already_in_flight(db, anime_id, chapter.chapter_num):
                skipped_in_flight.append(chapter.chapter_num)
                continue

            enqueue_lookahead_chapter.delay(
                anime_id=anime_id,
                manga_id=manga_id,
                chapter_id=chapter.chapter_id,
                chapter=str(chapter.chapter_num),
                page_count=chapter.page_count,
            )
            dispatched.append(chapter.chapter_num)

        log.info(
            "lookahead_triggered",
            dispatched=dispatched,
            skipped_in_flight=skipped_in_flight,
        )
        return LookaheadTriggerResult(
            dispatched=dispatched, skipped_in_flight=skipped_in_flight, skipped_bw_mode=False
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    async def _already_in_flight(db: AsyncSession, anime_id: str, chapter_num: int) -> bool:
        """Check whether this chapter already has a live/completed lookahead dispatch.

        Args:
            db:           Active async DB session.
            anime_id:      UUID string of the anime series.
            chapter_num:   Chapter number to check.

        Returns:
            True if a ``celery_jobs`` row for ``enqueue_lookahead_chapter``
            with matching ``anime_id``/``chapter`` args already has status
            ``"started"`` or ``"success"``.
        """
        # .limit(1): this is an existence check, not a uniqueness
        # constraint — under concurrent readers racing to trigger the same
        # chapter's lookahead, more than one matching row can legitimately
        # exist (no DB-level dedup on task_name+anime_id+chapter), which
        # made scalar_one_or_none() raise MultipleResultsFound and 500 the
        # whole request (found live via Phase 10 P10.2's load test).
        stmt = (
            select(CeleryJob.id)
            .where(
                CeleryJob.task_name == _LOOKAHEAD_TASK_NAME,
                CeleryJob.status.in_(_IN_FLIGHT_STATUSES),
                CeleryJob.args_json["anime_id"].astext == anime_id,
                CeleryJob.args_json["chapter"].astext == str(chapter_num),
            )
            .limit(1)
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none() is not None
