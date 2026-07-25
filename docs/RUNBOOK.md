# Clapy — Operations Runbook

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
Grafana at `http://localhost:3001`, folder "Clapy"):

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

Two stacked tiers (Architecture.md §10, P10.7):

| Tier | Limit | Key | Applies to |
|---|---|---|---|
| Per-IP backstop | 5 req/s (`settings.rate_limit_per_ip`) | client IP | Every route except `/health/*`. |
| Per-user | 60 req/min (`settings.rate_limit_per_user`) | JWT `sub` claim (falls back to IP if unauthenticated) | Real content routes only: chapter open, progress get/save, library, admin. |

Both are checked independently — a caller can trip either one. The
per-user tier exists so that many real users sharing one IP (a NAT, a
corporate proxy, or — as P10.2's load test literally did — 100 synthetic
readers sharing one test-runner IP) don't throttle each other; each
authenticated user gets their own 60/minute bucket. It's deliberately
**not** applied to the raw page-image endpoint (`GET .../page/{index}/image`)
— a single chapter open fans out into one image request per page plus
lookahead pre-fetch, which is normal, high-frequency, non-abusive traffic
by design, not a per-user "action."

If a legitimate client is getting throttled: raise `RATE_LIMIT_PER_IP` or
`RATE_LIMIT_PER_USER` in the environment (slowapi limit-string format,
e.g. `"10/second"` / `"120/minute"`). To add the per-user tier to a new
route, decorate it with `@limiter.limit(settings.rate_limit_per_user,
key_func=user_or_ip_key, override_defaults=False)` and add a `request:
Request` parameter — see `src/middleware/rate_limit.py`'s module
docstring for why `override_defaults=False` matters (without it, slowapi
silently drops the per-IP backstop on that route instead of stacking both).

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

---

## 9. Backup & restore (PostgreSQL)

```bash
make db-backup                              # dump clapy-postgres -> backups/<db>_<ts>.dump
make db-restore FILE=backups/<file>.dump    # restore (overwrites current data)
```

- `scripts/db_backup.sh` runs `pg_dump -Fc` (custom format — compressed,
  supports selective/parallel restore) *inside* the `clapy-postgres`
  container and streams the result to `./backups/` on the host (gitignored,
  local-disk-only). No local `pg_dump` binary or DB credentials on the host
  needed.
- `scripts/db_restore.sh` streams a dump back in via `pg_restore --clean
  --if-exists --no-owner` — drops and recreates every object the dump
  contains, then repopulates it. Run with no args for an interactive
  picker over `backups/*.dump` (newest first), or pass `--yes` to skip the
  confirmation prompt for scripted use.
- **Tested end-to-end** (Session 29): backed up a live 18-row
  `anime_metadata` table, deleted all 18 rows, restored, confirmed all 18
  came back and the backend's `/health/full` stayed green throughout.
- **What this does NOT cover** (honest scope, not built): point-in-time
  recovery (no WAL archiving is configured — a restore always lands you at
  the moment of the last `make db-backup`, not "5 minutes before the
  incident"), automated/scheduled backups (this is a manual, on-demand
  tool — wire it to cron or a CI job if unattended backups are needed),
  and off-host durable storage (dumps land on local disk only; copy them
  somewhere durable — S3, another host — before treating them as a real
  disaster-recovery asset).

---

## 10. Disaster recovery

### Draining Celery workers (stop accepting new jobs, finish in-flight ones)

Celery's prefork pool treats `SIGTERM` as a **warm shutdown** by default:
the worker stops pulling new tasks off its queue immediately but lets
whatever it's already executing finish first, then exits. A second
`SIGTERM` (or `SIGQUIT`) forces an immediate **cold shutdown** instead,
abandoning in-flight tasks.

```bash
# Warm shutdown (drain) — safe, waits for in-flight tasks:
kill -TERM <celery_worker_pid>          # or: pkill -TERM -f 'celery.*worker'

# Cold shutdown — abandons in-flight tasks, use only if a worker is stuck:
kill -TERM <celery_worker_pid>          # second SIGTERM within the same run
```

`scripts/stop_all.sh` already sends a single `SIGTERM` to the worker
process it started (a warm shutdown) rather than `SIGKILL` — this is the
same drain behavior, already wired into normal local shutdown. In a
multi-worker deployment, drain workers one at a time (not all at once) if
you want the queue to keep making progress while you cycle them.

Any task still `status='started'` in `celery_jobs` after a *cold* shutdown
(or a crash) is a job that was killed mid-flight — it will look "stuck," not
"failed." Re-dispatch it manually (there is no automatic sweep for this
today; `phases.md` never scoped one) or, if it's a colorization job, it'll
naturally get re-dispatched anyway the next time that page is opened
(`get_chapter_pages` only skips dispatch on an actual cache hit).

### Manual cache purge

Two options, depending on whether the API is reachable:

```bash
# 1. Via the API (requires the backend to be up) — scoped, colorized-pages only:
curl -X POST http://localhost:8000/admin/cache/purge \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"manga_id": "<manga_id>"}'          # add "chapter": "5" to scope further

# 2. Directly via redis-cli (works even if the backend is down) — nuclear,
#    wipes the ENTIRE cache db (colorized pages + B&W proxy + oauth state),
#    not just one manga:
docker exec clapy-redis redis-cli -n 0 FLUSHDB
```

Option 2 only touches logical db 0 (the app cache) — `-n 0` is
deliberate. Never run a bare `FLUSHALL` here: it would also wipe db 1
(the Celery broker) and db 2 (the result backend), silently dropping any
queued-but-not-yet-consumed colorization jobs along with the cache
(see infra/docker-compose.yml's Redis comment, P10.4). After either
option, the next chapter open just re-dispatches colorization as normal —
cache purge is always safe to do live, no restart needed.

---

## 11. Analytics & error tracking (P10.12/P10.13)

Both are entirely opt-in via env vars — code-complete and wired in, but
inert (a real no-op, not a broken call) until each var below is set. No
account creation is scriptable; each is a one-time, free, no-card signup:

| Service | What it's for | Free tier | Env var(s) | Where to get it |
|---|---|---|---|---|
| [PostHog](https://posthog.com) | Product analytics — pageviews + a few real events (`signed_in`, `chapter_opened`, ...), autocapture and session recording both off by default (`frontend/src/lib/analytics.ts`) | 1M events/mo, no card | `NEXT_PUBLIC_POSTHOG_KEY`, `NEXT_PUBLIC_POSTHOG_HOST` | Sign up → Project settings → "Project API Key" |
| [Sentry](https://sentry.io) | Frontend error tracking — every root/app-segment error boundary reports (`frontend/src/app/error.tsx`, `(app)/error.tsx`), plus server/edge runtime errors (`frontend/src/instrumentation.ts`) | Developer plan, free, no card | `NEXT_PUBLIC_SENTRY_DSN` (and optionally `SENTRY_ORG`/`SENTRY_PROJECT`/`SENTRY_AUTH_TOKEN` for sourcemap upload at build time) | Sign up → Create Next.js project → copy the DSN |

Set whichever vars apply in `frontend/.env.local` (dev) or the deploy
platform's environment settings (production) and redeploy — no code
changes needed either way.

---

## 12. Deployment, SSL, and domain (P10.15/P10.16)

**Frontend** deploys to [Vercel](https://vercel.com)'s free Hobby tier —
zero-config for this app (Next.js App Router, no custom server). SSL is
automatic and free on the assigned `*.vercel.app` subdomain — no
certificate management needed.

**Status: not currently deployed.** The Vercel project was deleted while the
frontend is being finished, and will be recreated afterwards. The steps below
are the ones that actually worked and remain the procedure to redeploy — but
`vercel link` will create a *new* project, and the old
`bhanot-clapy.vercel.app` hostname is released, so expect a different
subdomain unless it happens to still be free.

Two things to fix when recreating the project, both real problems the last
one had:

1. **Set Root Directory to `frontend`** in the project settings. Without it
   the Git integration builds from the repo root and fails with
   `Couldn't find any 'pages' or 'app' directory` — every Git-triggered
   deployment on the old project failed this way, and the only deployment
   that ever succeeded was a manual CLI one from inside `frontend/`.
2. **Decide whether Git auto-deploy is wanted at all.** The old project had
   it connected, so every push to any branch triggered a build. If manual
   `vercel --prod` is the intended workflow, disconnect the Git integration
   or add an Ignored Build Step.

Deploy steps (run from `frontend/`):

```bash
cd frontend
npx vercel link --yes                                  # first time only
echo "true" | npx vercel env add NEXT_PUBLIC_USE_MOCK_API production
npx vercel --prod --yes
npx vercel alias set <new-deployment-url> <your-stable-hostname>.vercel.app
```

The alias step is not automatic — a fresh `vercel --prod` mints a new
deployment URL each time, and the stable hostname needs to be re-pointed at
it explicitly. **Important**: run `vercel link` (and every
other `vercel` command) from `frontend/`, not the repo root — running it
from root auto-detects a "services" monorepo (frontend + backend) and
generates an unwanted `vercel.json` that wires the backend in as a
deployable service, which contradicts the "backend not deployed"
decision below. Delete that file and relink from `frontend/` if it ever
happens again.

**Why mock mode in production**: `NEXT_PUBLIC_USE_MOCK_API` defaults to
`true` unless explicitly set to `"false"` (see `frontend/.env.example`),
and since the backend isn't deployed, leaving it real-mode would mean
every live visitor's API calls point at an unreachable `localhost:8000`
— a broken demo. Explicitly setting it `true` for the Production
environment makes the live deploy a fully functional, self-contained
demo instead (the same mock catalog/reader fixtures this app has always
had as its offline-dev fallback).

**Custom domain**: deliberately not done. Vercel will attach any domain
you already own for free (Project → Settings → Domains, free automatic
SSL there too) — the only real cost is registering the domain itself
(~$10-15/yr from a registrar), which is a decision for you to make, not
something to buy on your behalf. If you already own a domain, pointing it
at the Vercel deployment takes about 2 minutes.

**Backend**: intentionally not deployed as part of this pass (explicit
scope decision — see the branch's own history). The backend needs a real
GPU host to be meaningfully live (Open Issue #11 — no GPU/weights exist
in any environment this project has run in so far); a CPU-only staging
box would only prove the API boots, not that colorization works, which
isn't worth the cost of a running server for. Revisit when a real GPU
deploy target (existing hardware, or a paid cloud GPU instance) is
available.
