"""src/utils/metrics.py

Purpose: Central Prometheus metric objects for the remainder of PRD F-4.4's
         list not already covered by ``gpu_monitor.py`` (P4.2, which owns
         ``gpu_memory_used_bytes``/``gpu_memory_reserved_bytes``): cache
         hit/miss counters, inference duration histogram, and Celery queue
         depth. ``prometheus_client`` uses one process-wide default
         registry, so metrics defined here coexist with ``gpu_monitor.py``'s
         without any wiring between the two modules.
PRD: F-4.4
Phase: P6.6
"""

from __future__ import annotations

import redis.asyncio as aioredis
import structlog
from prometheus_client import Counter, Gauge, Histogram

from src.config.settings import get_settings

logger = structlog.get_logger()

CACHE_HITS_TOTAL = Counter(
    "cache_hits_total",
    "Total cache hits, by cache domain.",
    ["cache_type"],
)
CACHE_MISSES_TOTAL = Counter(
    "cache_misses_total",
    "Total cache misses, by cache domain.",
    ["cache_type"],
)
INFERENCE_DURATION_SECONDS = Histogram(
    "inference_duration_seconds",
    "Wall-clock duration of one page colorization task, start to finish.",
    buckets=(1, 5, 10, 30, 60, 120),
)
QUEUE_DEPTH = Gauge(
    "queue_depth",
    "Number of pending messages waiting in a Celery queue.",
    ["queue"],
)

_DEFAULT_QUEUES = ("high", "low", "extraction")


def record_cache_hit(cache_type: str) -> None:
    """Increment the cache-hit counter for *cache_type* (e.g. ``"colorized_page"``)."""
    CACHE_HITS_TOTAL.labels(cache_type=cache_type).inc()


def record_cache_miss(cache_type: str) -> None:
    """Increment the cache-miss counter for *cache_type*."""
    CACHE_MISSES_TOTAL.labels(cache_type=cache_type).inc()


def record_inference_duration(seconds: float) -> None:
    """Record one colorization task's wall-clock duration."""
    INFERENCE_DURATION_SECONDS.observe(seconds)


async def sample_queue_depths(queues: tuple[str, ...] = _DEFAULT_QUEUES) -> dict[str, int]:
    """Sample and publish current Celery queue depths.

    Celery's Redis broker stores each queue as a plain Redis list keyed by
    the queue name, so depth is just ``LLEN`` — no Celery inspection API
    (which requires live, responsive workers) is needed.

    Args:
        queues: Queue names to sample. Defaults to the three real queues
                (``dlq`` is DB-backed per Architecture.md §7, not a Redis list).

    Returns:
        Mapping of queue name to current pending-message count.
    """
    settings = get_settings()
    client: aioredis.Redis = aioredis.Redis.from_url(
        settings.celery_broker_url, decode_responses=False
    )
    try:
        depths: dict[str, int] = {}
        for queue in queues:
            length = await client.llen(queue)  # type: ignore[misc]  # redis-py stubs return Any
            depths[queue] = int(length)
            QUEUE_DEPTH.labels(queue=queue).set(depths[queue])
        return depths
    finally:
        await client.aclose()
