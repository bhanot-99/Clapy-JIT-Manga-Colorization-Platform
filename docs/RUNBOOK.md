# Neural Palette — Operations Runbook

> Scope: the pieces of the system that exist as of Phase 6 (Caching, Delivery, & Observability).
> This is not a general FastAPI/Celery tutorial — it documents *this* system's actual failure modes and knobs.

---

## 1. Starting the stack

```bash
make dev-up              # postgres, redis, prometheus, grafana, pgadmin (docker compose)
make dev-backend         # FastAPI on :8000
make dev-worker-high     # Celery worker, `high` queue (current chapter)
make dev-worker-low      # Celery worker, `low` queue (lookahead ch N+1..N+5)
make dev-worker-extraction  # Celery worker, `extraction` queue (DNA extraction)
make dev-beat            # Celery beat (daily DNA extraction cron)
```

Each worker process exposes its own Prometheus endpoint on `:9808`
(`settings.worker_metrics_port`) — see §4. Only start one worker at a time
locally unless you've changed that port per-process, or only the first one
to bind will actually serve metrics (see `src/config/celery.py`'s
`_start_worker_metrics_server` docstring).

---

## 2. Health checks

| Endpoint | Meaning |
|---|---|
| `GET /health/live` | Process is up. No dependency checks. Rate-limit exempt. |
| `GET /health/ready` | DB + Redis reachable. 503 if either is down. Rate-limit exempt. |
| `GET /health/full` | Same as `/ready` plus version/env metadata. Rate-limit exempt. |

If `/health/ready` returns 503, check `checks.database`/`checks.redis` in the
response body for which dependency failed and why.

---

## 3. Logs & correlation

All logs are single-line JSON (structlog). Every HTTP request gets a
`request_id` (from `X-Request-ID` if the caller sent one, else generated).
That same `request_id` propagates onto any Celery task the request
dispatches via `PriorityRouter.dispatch()` (`utils/correlation.py`, P6.10) —
grep both the API process's and the worker process's logs for the same
`request_id` to follow one user's request end-to-end across the process
boundary.

Tasks dispatched from cron (DNA extraction, lookahead) carry no
`request_id` — correlate those by `celery_task_id` instead (also in every
log line for that task).

---

## 4. Metrics & dashboards

Two separate Prometheus scrape targets — they are different OS processes:

| Target | Port | What it has |
|---|---|---|
| `clapy-backend` | 8000 (`/metrics`) | `cache_hits_total`/`cache_misses_total`, `queue_depth` |
| `clapy-celery-worker` | 9808 (`settings.worker_metrics_port`) | `gpu_memory_used_bytes`/`gpu_memory_reserved_bytes`, `inference_duration_seconds` |

Config: `infra/monitoring/prometheus.yml`. Dashboards (auto-provisioned into
Grafana at `http://localhost:3001`, folder "Neural Palette"):

- **GPU Health** — allocated/reserved bytes, thresholds at the configured
  warning (85%) / critical (95%) fractions of `settings.gpu_memory_limit_gb`.
- **Queue Depth** — pending messages per `high`/`low`/`extraction` queue.
  `dlq` never appears here — it's DB-backed (`celery_jobs.status="failed"`),
  not a real Redis queue.
- **Cache Hit Ratio** — `colorized_page` and `bw_proxy` domains, separately.
- **Inference Latency** — p50/p95/p99 of `inference_duration_seconds`.

**Known gap:** `queue_depth` and the GPU gauges only update when something
actually calls `sample_queue_depths()` / `GPUMonitor.sample()` — as of P6.6,
nothing calls either on a schedule yet. Until a periodic caller exists
(tracked as future work, same "built ahead of its caller" pattern as
`PriorityRouter`), those panels will show stale or zero values between
whatever ad hoc calls happen to occur.

---

## 5. Common failure modes

### Circuit breaker open (MangaDex or Consumet)

Symptom: `CircuitOpenError` in logs, `circuit_opened` event with
`name="mangadex"` or `name="consumet"`. Trips after 3 failures in 60s, stays
open 5 minutes, then allows one probe (HALF_OPEN). No manual action needed
— it self-recovers. If it's stuck open past 5 minutes, the upstream
(MangaDex/Consumet) is still down; check their status directly.

### GPU OOM / `gpu_alert` critical log event

The system is fail-open by design (Architecture.md principle #5): a
worker hitting OOM retries once at reduced steps
(`settings.inference_oom_retry_steps`), then falls back to the original B&W
crop for that panel (`PanelState.fallback_used`) rather than failing the
whole page. If `gpu_alert` (critical) fires repeatedly, check the GPU
Health dashboard — either GPU memory is genuinely exhausted (reduce
`celery_high_queue_concurrency`/`celery_low_queue_concurrency`, since each
concurrent worker process holds its own model copy) or a leak exists
(`GPUMonitor().empty_cache()` is a manual escape hatch, not a fix for a
real leak).

### Failed jobs / DLQ

There is no separate DLQ queue — failed tasks (retries exhausted) are rows
in `celery_jobs` with `status='failed'`. Query directly:

```sql
SELECT id, task_name, queue, retry_count, failed_reason, created_at
FROM celery_jobs
WHERE status = 'failed'
ORDER BY created_at DESC
LIMIT 50;
```

`audit_logs` has a matching `inference.failed` / `dna.extraction_failed`
row with more context in its `payload` JSONB column for the same
task/entity.

### Rate limited (429)

Default: 5 req/s per IP (`settings.rate_limit_per_ip`), everywhere except
`/health/*`. If a legitimate client is getting throttled, either raise
`RATE_LIMIT_PER_IP` in the environment, or (once a real per-user-keyed
route exists) add a `@limiter.limit(...)` decorator for a per-user tier —
see `src/middleware/rate_limit.py`'s module docstring.

---

## 6. Admin operations

Both require `Authorization: Bearer <jwt>` or `X-API-Key: <settings.api_key>`.

```bash
# Force a fresh DNA re-extraction for one anime, outside the daily cron cycle.
# NOTE: the path takes anime_metadata.id (anime_id), not a MangaDex manga_id
# -- there is no schema linking the two today. See routers/admin.py's docstring.
curl -X POST http://localhost:8000/admin/reindex/<anime_id> \
  -H "X-API-Key: $API_KEY"

# Purge cached colorized pages for a manga (optionally scoped to one chapter).
# Does NOT touch the B&W proxy cache (that's immutable source content).
curl -X POST http://localhost:8000/admin/cache/purge \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"manga_id": "<manga_id>", "chapter": "5"}'
```

---

## 7. Distributed tracing (opt-in, off by default)

Set `ENABLE_DISTRIBUTED_TRACING=true`. Without
`OTEL_EXPORTER_OTLP_ENDPOINT` set, spans print to stdout via a console
exporter (usable for local dev, no collector needed). With it set, spans
export to that OTLP endpoint (e.g. Jaeger/Tempo) instead. There is real
per-request overhead — leave this off in production until a real collector
is provisioned.

---

## 8. Regenerating API docs

```bash
make export-openapi   # writes docs/openapi.json from the live FastAPI schema
```

Interactive docs are also always available at `/docs` (Swagger UI) and
`/redoc` when `settings.app_env != "prod"`.
