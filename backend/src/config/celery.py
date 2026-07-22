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

P6.7 adds a ``worker_process_init`` hook that starts a small per-process
Prometheus HTTP server (``settings.worker_metrics_port``) so worker-side
metrics are actually scrapeable — see that signal handler's own docstring
for its prefork-concurrency caveat.
"""

from __future__ import annotations

import structlog
from celery import Celery
from celery.signals import worker_process_init
from kombu import Queue
from prometheus_client import start_http_server

from src.celery_app.beat_schedule import build_beat_schedule
from src.config.settings import get_settings

logger = structlog.get_logger()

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


@worker_process_init.connect  # type: ignore[untyped-decorator]  # celery's signal decorator ships no type stubs
def _start_worker_metrics_server(**kwargs: object) -> None:
    """Expose this worker process's Prometheus registry over HTTP (P6.7).

    Every Celery worker is a separate OS process from the FastAPI app, so
    metrics recorded worker-side (``gpu_memory_used_bytes``/
    ``inference_duration_seconds`` via ``colorize_page``) live in a
    registry FastAPI's own ``/metrics`` mount (``main.py``) can never see.
    This starts a small dedicated HTTP server per worker process so
    Prometheus can scrape it directly (see
    ``infra/monitoring/prometheus.yml``'s ``clapy-celery-worker`` job).

    Known limitation: with a prefork pool at ``--concurrency > 1``, every
    sibling process calls this at startup but only the first to bind the
    port actually serves — the rest fail with ``OSError`` (port already in
    use), logged here as a warning rather than raised (fail-open, per
    Architecture.md principle #5). Their own metrics stay correct
    in-process but are invisible to this one scrape target. A complete fix
    needs ``prometheus_client``'s multiprocess mode (a shared
    ``PROMETHEUS_MULTIPROC_DIR`` + file-based collector), a larger change
    deferred rather than built speculatively (rules.md B14).
    """
    try:
        start_http_server(_settings.worker_metrics_port)
        logger.info("worker_metrics_server_started", port=_settings.worker_metrics_port)
    except OSError as exc:
        logger.warning(
            "worker_metrics_server_bind_failed",
            port=_settings.worker_metrics_port,
            error=str(exc),
        )
