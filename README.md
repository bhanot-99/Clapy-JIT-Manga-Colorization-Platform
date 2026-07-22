# Neural Palette

> **Color arrives in a blink.**
> Stateless AI middleware that colorizes black-and-white manga in real time.

[![Status](https://img.shields.io/badge/status-work%20in%20progress-orange)](#status)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python%203.10%2B-009688)](./backend/)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2014%20%2B%20TS-000000)](./frontend/)
[![License](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

---

## ⚠️ Project status: work in progress — not finished, not live

**This project is under active development and is not deployed anywhere, has no live service, and cannot yet colorize a single real manga page end-to-end.** There is no public URL, no hosted API, no demo. Everything below runs locally, in a dev environment, against your own Docker containers.

- **7 of 10 build phases complete** — backend data/ingestion/DNA-extraction, the AI colorization pipeline itself, the task-queue/priority/lookahead layer, and the caching/delivery/observability layer.
- **Inference pipeline exists and is fully unit/algorithm-tested** (SDXL + ControlNet + LoRA + YOLO + Celery task queue), but the actual SDXL/YOLOv8 model weights have never been downloaded or run against a real GPU in this environment — every stage is real code, exercised with injected fakes in place of the multi-GB model downloads.
- **No usable frontend** — the Next.js app is a hello-world skeleton; the reader UI is Phases 7–8, not started.
- **Caching/observability layer is built and live-verified** — Redis caching, a B&W proxy cache, WebSocket push, Prometheus metrics (API + per-Celery-worker), Grafana dashboards, opt-in OpenTelemetry tracing, rate limiting, and combined JWT/API-key auth. Phase 7 (frontend) is next; Phase 9 (hardening, deployment) is not started.
- Everything described as "done" below has been unit-tested and, where practical, live-verified against real Postgres/Redis/Prometheus/Grafana and a real Celery worker in a local dev environment — but none of it has been exercised against a real GPU, a real S3 bucket, or real manga/anime content yet.

See the [Status](#status) section below for the current phase-by-phase state.

---

## What is this?

Neural Palette pulls raw black-and-white manga pages from third-party APIs (MangaDex), applies pre-extracted "Visual DNA" — color palettes, tone curves, and LoRA style vectors derived from the anime adaptation — and streams colorized output to users via WebSocket with progressive lookahead.

**The core innovation:** store ~10 MB of *style math* per series instead of gigabytes of pre-colored images. Be a calculator, not a hard drive.

```
Traditional:   1.2 GB per manga × 10,000 series = ~12 TB of CDN cost
Neural Palette: ~10 MB per series × 10,000 series = ~100 GB of style math
```

That's the vision. What actually exists today is the ingestion + offline DNA-extraction backend, the AI colorization pipeline that turns a style file + a B&W page into a colorized one, the Celery task queue that runs that pipeline at "current chapter" vs. "pre-colorize what's next" priority, and the caching/delivery/observability layer (Redis caching, WebSocket push, Prometheus/Grafana, rate limiting, auth) that sits in front of it. What's still missing is a real reader to put any of this in front of (Phase 7-8 frontend/reader UI).

---

## Quickstart (local dev)

### Prerequisites
- Python 3.10+ and [Poetry](https://python-poetry.org/) (dependency management for `backend/`)
- Node.js 18.17+ (for `frontend/`, skeleton only right now)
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

### Frontend (skeleton only — no reader UI yet)

```bash
cd frontend
pnpm install
pnpm dev
```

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
├── frontend/                # Next.js 14 (App Router, TS strict) — skeleton only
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
| P7 — Frontend Foundation | ⬜ **Next** |
| P8 — Reader UX & Colorization Integration | ⬜ |
| P9 — Hardening, Polish, MVP Deployment | ⬜ |

**7 / 10 phases complete.** No MVP, no deployment, no live demo yet.

---

## License

MIT. See [LICENSE](./LICENSE).
