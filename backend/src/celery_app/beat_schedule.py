"""src/celery_app/beat_schedule.py

Purpose: Builds the Celery beat schedule dict — a single daily cron entry
         that dispatches pending DNA extractions (see
         ``dispatch_daily_dna_extractions`` in
         ``src/celery_app/tasks/dna_extraction.py``) off-peak, per the
         Architecture.md ``extraction`` queue policy. Wired into
         ``celery_app.conf`` by ``src/config/celery.py``.
PRD: F-1.12
Phase: P3.9
"""

from __future__ import annotations

from typing import Any

from celery.schedules import crontab

from src.config.settings import get_settings

DAILY_DNA_EXTRACTION_ENTRY = "daily-dna-extraction-dispatch"
_DISPATCH_TASK_NAME = "src.celery_app.tasks.dna_extraction.dispatch_daily_dna_extractions"


def build_beat_schedule() -> dict[str, dict[str, Any]]:
    """Build the beat schedule dict for the DNA-extraction cron.

    Returns:
        An empty dict if ``settings.enable_dna_extraction_cron`` is
        ``False``. Otherwise a single entry that fires
        ``dispatch_daily_dna_extractions`` once a day at 03:00 UTC
        (off-peak, per the ``extraction`` queue's "off-peak only" policy)
        on the ``extraction`` queue.
    """
    settings = get_settings()
    if not settings.enable_dna_extraction_cron:
        return {}

    return {
        DAILY_DNA_EXTRACTION_ENTRY: {
            "task": _DISPATCH_TASK_NAME,
            "schedule": crontab(hour=3, minute=0),
            "options": {"queue": "extraction"},
        },
    }
