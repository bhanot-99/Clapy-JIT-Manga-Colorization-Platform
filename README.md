# Neural Palette

> **Color arrives in a blink.**
> Stateless AI middleware that colorizes black-and-white manga in real time.

[![Status](https://img.shields.io/badge/status-work%20in%20progress-orange)](#status)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python%203.10%2B-009688)](./backend/)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2016%20%2B%20TS-000000)](./frontend/)
[![License](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

---

## ⚠️ Project status: work in progress — not finished, not live

**This project is under active development and is not deployed anywhere, has no live service, and cannot yet colorize a single real manga page end-to-end.** There is no public URL, no hosted API, no demo. Everything below runs locally, in a dev environment, against your own Docker containers.

- **9 of 10 build phases complete** — backend data/ingestion/DNA-extraction, the AI colorization pipeline itself, the task-queue/priority/lookahead layer, the caching/delivery/observability layer, a full frontend (design system, landing, auth, browse, library, profile), and the reader itself wired to real backend endpoints.
- **Inference pipeline exists and is fully unit/algorithm-tested** (SDXL + ControlNet + LoRA + YOLO + Celery task queue), but the actual SDXL/YOLOv8 model weights have never been downloaded or run against a real GPU in this environment — every stage is real code, exercised with injected fakes in place of the multi-GB model downloads. This is the actual reason nothing colorizes end-to-end yet, not missing plumbing.
- **The reader is real, not a mock-up** — real auth (JWT, no persisted accounts yet — see below), a real `GET /manga/{id}/chapter/{chapter}` that resolves a real MangaDex chapter and dispatches real Celery colorization jobs, real reading-progress/library persistence, and a Redis Pub/Sub bridge that pushes a finished page to a live WebSocket client across process boundaries. Live-verified against a real MangaDex title, a real Postgres/Redis, and a real Celery worker (which correctly fails at "no GPU weights," the expected stopping point).
- **Browse/catalog is still mock data** — there's no real "list/search manga" or "get manga by id" backend endpoint yet, so the frontend defaults to `NEXT_PUBLIC_USE_MOCK_API=true`. Flipping it off breaks Browse and the reader's title/cover lookup; the reader's own endpoints (chapter, progress, library, image serving) work fine against a real backend today, catalog browsing doesn't yet.
- **Caching/observability layer is built and live-verified** — Redis caching, a B&W proxy cache, WebSocket push, Prometheus metrics (API + per-Celery-worker), Grafana dashboards, opt-in OpenTelemetry tracing, rate limiting, and combined JWT/API-key auth.
- Everything described as "done" below has been unit-tested and, where practical, live-verified against real Postgres/Redis/Prometheus/Grafana, a real Celery worker, and (for the reader) a real MangaDex title — but none of it has been exercised against a real GPU, a real S3 bucket, or a deployed environment yet. Phase 9 (hardening, MVP deployment) is what's left.

See the [Status](#status) section below for the current phase-by-phase state.

---

## What is this?

Neural Palette pulls raw black-and-white manga pages from third-party APIs (MangaDex), applies pre-extracted "Visual DNA" — color palettes, tone curves, and LoRA style vectors derived from the anime adaptation — and streams colorized output to users via WebSocket with progressive lookahead.

**The core innovation:** store ~10 MB of *style math* per series instead of gigabytes of pre-colored images. Be a calculator, not a hard drive.

```
Traditional:   1.2 GB per manga × 10,000 series = ~12 TB of CDN cost
Neural Palette: ~10 MB per series × 10,000 series = ~100 GB of style math
```

That's the vision. What actually exists today is the ingestion + offline DNA-extraction backend, the AI colorization pipeline that turns a style file + a B&W page into a colorized one, the Celery task queue that runs that pipeline at "current chapter" vs. "pre-colorize what's next" priority, the caching/delivery/observability layer (Redis caching, WebSocket push, Prometheus/Grafana, rate limiting, auth) that sits in front of it, and a real reader frontend wired to all of it — sign in, open a chapter, the page dispatches for colorization and pushes back over a WebSocket the moment it's done. What's still missing: real SDXL/YOLOv8 weights have never been run against a real GPU (every stage above is real code, verified with injected fakes in place of the multi-GB downloads), the manga catalog/search is still mock data, and there's no deployment.

---

## Quickstart (local dev)

### Prerequisites
- Python 3.10+ and [Poetry](https://python-poetry.org/) (dependency management for `backend/`)
- Node.js 18.17+ (for `frontend/`)
- Docker (for local Postgres + Redis)

### Backend bring-up

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate   # first time only
poetry install                                        # installs into the active venv

docker compose -f ../infra/docker-compose.yml up -d postgres redis
poetry run alembic upgrade head                       # creates all tables

poetry run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

Then check:
- **API docs:** http://localhost:8000/docs
- **Liveness:** http://localhost:8000/health/live
- **Full health (DB + Redis):** http://localhost:8000/health/full

### Celery (offline DNA extraction + page colorization/lookahead — not needed for the API itself)

```bash
cd backend
# One combined worker across all queues (simplest, for local dev):
poetry run celery -A src.config.celery.celery_app worker -Q high,low,extraction -l info

# Or one dedicated worker process per queue, with the concurrency Architecture.md's
# 70/30 GPU split implies (also available as `make dev-worker-high|low|extraction`):
poetry run celery -A src.config.celery.celery_app worker -Q high --concurrency=4 -l info
poetry run celery -A src.config.celery.celery_app worker -Q low --concurrency=2 -l info
poetry run celery -A src.config.celery.celery_app worker -Q extraction --concurrency=1 -l info

poetry run celery -A src.config.celery.celery_app beat -l info   # daily extraction cron
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. Defaults to `NEXT_PUBLIC_USE_MOCK_API=true` (see `frontend/.env.example`) — the catalog/browse pages need this since there's no real manga-listing backend endpoint yet, but it also means the reader shows mock data by default. To exercise the real reader backend end-to-end, set `NEXT_PUBLIC_USE_MOCK_API=false` in `frontend/.env.local`, sign in, and open `/read/{anime_id}/{chapter}` for an `anime_metadata` row you've given a real `external_id` (MangaDex manga UUID) — see `backend/src/routers/reader.py`'s module docstring for the request lifecycle this actually drives.

### Quality gates

```bash
cd backend
poetry run ruff check src tests
poetry run black --check src tests
poetry run mypy src
poetry run pytest
```

`make install` / `make dev-up` / `make dev-backend` targets also exist in the root `Makefile` as a lighter-weight alternative, but the Poetry flow above is what this project's own backend is actually developed and tested against.

---

## Project layout

```
CLAPY/
├── backend/                # FastAPI + Celery (Poetry-managed, backend/.venv is canonical)
│   └── README.md            # Backend setup + test commands
├── frontend/                # Next.js (App Router, TS strict) — full app, reader wired to the real backend
│   └── README.md             # Frontend setup + scripts
├── infra/                    # docker-compose for local dev (postgres, redis, prometheus, grafana)
├── scripts/                   # checkpoint.sh, restore.sh, dev_up.sh, lint.sh, seed_db.py
├── checkpoints/                # recovery snapshot manifests (tarballs are gitignored)
│
└── README.md                  # You are here
```

> **Note:** the planning and state-tracking docs referenced throughout this project's history (`PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`, `PROGRESS.md`, `current.md`, `CLAUDE.md`) are maintained locally by the maintainer/AI-agent workflow but are **intentionally gitignored** — none of them exist in a fresh clone of this repo. This README's [Status](#status) section is the only build-state summary that's actually committed.

---

## Documentation index

| Doc | Read when… |
|---|---|
| [backend/README.md](./backend/README.md) | You're setting up or running the backend. |
| [frontend/README.md](./frontend/README.md) | You're setting up or running the frontend. |

---

## Recovery / checkpoints

Every phase ends with a checkpoint. To roll back:

```bash
make restore TAG=cp-p0-end          # hard reset to that tag
./scripts/restore.sh                # interactive picker
./scripts/checkpoint.sh manual "before risky change"   # ad-hoc save
```

Checkpoint manifests live under `checkpoints/`; the tarballs themselves are gitignored local recovery artifacts, not part of this repo.

---

## Status

| Phase | Status |
|---|---|
| Foundation planning docs (local, gitignored — see note above) | ✅ |
| P0 — Repository & Foundation Setup | ✅ |
| P1 — Database, Config, Logging, Health | ✅ (live-verified against real Postgres + Redis) |
| P2 — Dual-Ingestion Frame Extraction | ✅ (102 tests) |
| P3 — Offline DNA Clustering Engine | ✅ (131 tests, live-verified against real Postgres + Redis) |
| P4 — Core JIT Inference Wrapper | ✅ (204 tests; real SDXL/YOLOv8 weights not yet downloaded/run) |
| P5 — Task Queue, Priority Routing & Lookahead | ✅ (234 tests, live-verified against real Postgres + Redis + Celery broker) |
| P6 — Caching, Delivery & Observability | ✅ (285 tests, live-verified against real Postgres/Redis/Prometheus/Grafana + a real Celery worker) |
| P7 — Frontend Foundation | ✅ (design system, landing, auth, browse, library, reader, profile — browse/catalog reads mock data, no real listing endpoint yet) |
| P8 — Reader UX & Colorization Integration | ✅ (326 backend tests, 10 frontend unit + 4 e2e; live-verified against real Postgres/Redis/a real MangaDex title/a real Celery worker — 2 real bugs found & fixed in that pass) |
| P9 — Hardening, Polish, MVP Deployment | ⬜ **Next** |

**9 / 10 phases complete.** No MVP, no deployment, no live demo yet — and no page has ever actually been colorized against a real GPU (see above).

---

## License

MIT. See [LICENSE](./LICENSE).
