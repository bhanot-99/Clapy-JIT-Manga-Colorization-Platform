"""Celery application instance — the shared task queue for all
``src.celery_app.tasks.*`` modules.

Redis serves as both broker and result backend (ADR-0002). Registers the
``high``, ``low``, and ``extraction`` queues per Architecture.md §7.
``dlq`` is not a real Celery queue — failed tasks are persisted as rows in
``celery_jobs`` with ``status="failed"`` (rules.md A12); there is nothing
to route to.

Phase 5.1 — the queue/app skeleton was pulled forward as a P3.8
prerequisite (the ``extraction`` task needed a real ``Celery`` app to
register against). This session (P5.1 completion) adds the ``high``/``low``
routing: ``colorize_page`` (P5.2) defaults to ``high`` (current-chapter
reads) and ``enqueue_lookahead_chapter`` (P5.3) defaults to ``low``
(pre-colorization). Callers can still override the queue per-dispatch via
``apply_async(queue=...)`` — ``lookahead.py`` does exactly that to force
its fanned-out ``colorize_page`` calls onto ``low`` regardless of that
task's own default route.

Per-queue concurrency (P5.8) is a worker-startup concern, not something
expressible in this shared ``celery_app.conf`` (a single Celery app can
back multiple independent worker *processes*, each bound to one queue with
its own ``--concurrency``) — see ``settings.celery_{high,low,extraction}_
queue_concurrency`` and the ``make dev-worker-{high,low,extraction}``
targets, which read those settings' defaults.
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
    include=[
        "src.celery_app.tasks.dna_extraction",
        "src.celery_app.tasks.colorization",
        "src.celery_app.tasks.lookahead",
    ],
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
        "src.celery_app.tasks.colorization.*": {"queue": "high"},
        "src.celery_app.tasks.lookahead.*": {"queue": "low"},
    },
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    result_expires=86400,
    timezone="UTC",
    enable_utc=True,
    beat_schedule=build_beat_schedule(),
)
