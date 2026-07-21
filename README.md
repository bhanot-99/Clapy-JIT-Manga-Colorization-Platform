# Neural Palette

> **Color arrives in a blink.**
> Stateless AI middleware that colorizes black-and-white manga in real time.

[![Status](https://img.shields.io/badge/status-work%20in%20progress-orange)](./current.md)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python%203.10%2B-009688)](./backend/)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2014%20%2B%20TS-000000)](./frontend/)
[![License](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

---

## ⚠️ Project status: work in progress — not finished, not live

**This project is under active development and is not deployed anywhere, has no live service, and cannot yet colorize a single real manga page end-to-end.** There is no public URL, no hosted API, no demo. Everything below runs locally, in a dev environment, against your own Docker containers.

- **3 of 10 build phases complete** (backend data/ingestion/DNA-extraction layers only).
- **No inference pipeline yet** — the actual AI colorization step (SDXL + ControlNet + LoRA + YOLO) is Phase 4, not started.
- **No usable frontend** — the Next.js app is a hello-world skeleton; the reader UI is Phases 7–8, not started.
- **No caching/delivery/auth layer** — Phases 5, 6, 9 (task queue, WebSocket streaming, hardening, deployment) are not started.
- Everything described as "done" below has been unit-tested and, where practical, live-verified against real Postgres/Redis in a local dev environment — but none of it has been exercised against a real GPU, a real S3 bucket, or real manga/anime content yet.

See [current.md](./current.md) for the exact, up-to-date state — it's updated after every meaningful change and is more current than this file will ever be.

---

## What is this?

Neural Palette pulls raw black-and-white manga pages from third-party APIs (MangaDex), applies pre-extracted "Visual DNA" — color palettes, tone curves, and LoRA style vectors derived from the anime adaptation — and streams colorized output to users via WebSocket with progressive lookahead.

**The core innovation:** store ~10 MB of *style math* per series instead of gigabytes of pre-colored images. Be a calculator, not a hard drive.

```
Traditional:   1.2 GB per manga × 10,000 series = ~12 TB of CDN cost
Neural Palette: ~10 MB per series × 10,000 series = ~100 GB of style math
```

That's the vision. What actually exists today is the ingestion + offline DNA-extraction backend described below — the part that turns anime episodes into those ~10 MB style files. The part that uses them to colorize a manga page in real time doesn't exist yet.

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

### Celery (needed for Phase 3's offline DNA extraction, not for the API itself)

```bash
cd backend
poetry run celery -A src.config.celery.celery_app worker -Q high,low,extraction -l info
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
├── current.md                 # Current build state — read this first
└── README.md                  # You are here
```

> **Note:** the planning docs referenced throughout this project's history (`PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`, `PROGRESS.md`, `CLAUDE.md`) are maintained locally by the maintainer/AI-agent workflow but are **intentionally gitignored** — they won't exist in a fresh clone of this repo. `current.md` is the one build-state doc that *is* committed and tracked.

---

## Documentation index

| Doc | Read when… |
|---|---|
| [current.md](./current.md) | You want the current build state — phase-by-phase, what's done, what's next. |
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
| P4 — Core JIT Inference Wrapper | ⬜ **Next** |
| P5 — Task Queue, Priority Routing & Lookahead | ⬜ |
| P6 — Caching, Delivery & Observability | ⬜ |
| P7 — Frontend Foundation | ⬜ |
| P8 — Reader UX & Colorization Integration | ⬜ |
| P9 — Hardening, Polish, MVP Deployment | ⬜ |

**3 / 10 phases complete.** No MVP, no deployment, no live demo yet. See [current.md](./current.md) for the live state.

---

## License

MIT. See [LICENSE](./LICENSE).
