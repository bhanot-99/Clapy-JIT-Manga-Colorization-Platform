"""Celery application instance — the shared task queue for all
``src.celery_app.tasks.*`` modules.

Redis serves as both broker and result backend (ADR-0002). Registers the
``high``, ``low``, and ``extraction`` queues per Architecture.md §7.
``dlq`` is not a real Celery queue — failed tasks are persisted as rows in
``celery_jobs`` with ``status="failed"`` (rules.md A12); there is nothing
to route to.

Phase 5.1 — pulled forward as a P3.8 prerequisite (the ``extraction``
task defined in ``src/celery_app/tasks/dna_extraction.py`` needs a real
``Celery`` app instance to register against). Full worker/routing/lookahead
wiring for the ``high``/``low`` queues remains Phase 5 scope.
"""

from __future__ import annotations

from celery import Celery
from kombu import Queue

from src.celery_app.beat_schedule import build_beat_schedule
from src.config.settings import get_settings

_settings = get_settings()

celery_app = Celery(
    "neural_palette",
    broker=_settings.celery_broker_url,
    backend=_settings.celery_result_backend,
    include=["src.celery_app.tasks.dna_extraction"],
)

celery_app.conf.update(
    task_time_limit=_settings.celery_task_time_limit,
    task_soft_time_limit=_settings.celery_task_soft_time_limit,
    task_default_queue="low",
    task_queues=(
        Queue("high"),
        Queue("low"),
        Queue("extraction"),
    ),
    task_routes={
        "src.celery_app.tasks.dna_extraction.*": {"queue": "extraction"},
    },
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    result_expires=86400,
    timezone="UTC",
    enable_utc=True,
    beat_schedule=build_beat_schedule(),
)
