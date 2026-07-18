# Neural Palette

> **Color arrives in a blink.**
> Stateless AI middleware that colorizes black-and-white manga in real time.

[![Status](https://img.shields.io/badge/status-Phase%202%20Complete-brightgreen)](./PROGRESS.md)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python%203.10%2B-009688)](./backend/)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2014%20%2B%20TS-000000)](./frontend/)
[![License](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

---

## What is this?

Neural Palette pulls raw black-and-white manga pages from third-party APIs (MangaDex), applies pre-extracted "Visual DNA" — color palettes, tone curves, and LoRA style vectors derived from the anime adaptation — and streams colorized output to users via WebSocket with progressive lookahead.

**The core innovation:** store ~10 MB of *style math* per series instead of gigabytes of pre-colored images. Be a calculator, not a hard drive.

```
Traditional:   1.2 GB per manga × 10,000 series = ~12 TB of CDN cost
Neural Palette: ~10 MB per series × 10,000 series = ~100 GB of style math
```

---

## Quickstart (local dev)

### Prerequisites
- Python 3.10+
- Node.js 18.17+
- Docker (recommended) — or run postgres+redis natively

### One-command bring-up

```bash
make install        # install backend (pip) + frontend (npm) deps
make dev-up         # start postgres, redis, prometheus, grafana, pgadmin
make dev-backend    # terminal 1: FastAPI on :8000
make dev-frontend   # terminal 2: Next.js on :3000
```

Then open:
- **Frontend:** http://localhost:3000
- **API docs:** http://localhost:8000/docs
- **Health:** http://localhost:8000/health/live
- **Grafana:** http://localhost:3001 (admin / admin)
- **pgAdmin:** http://localhost:5050 (admin@local.dev / admin)

### Quality gates

```bash
make lint           # ruff + black + eslint
make typecheck      # mypy + tsc
make test           # pytest + vitest
make test-coverage  # backend coverage report
```

---

## Project layout

```
CLAPY/
├── backend/                # FastAPI + Celery (Poetry-managed)
├── frontend/               # Next.js 14 (App Router, TS strict)
├── infra/                  # docker-compose for local dev
├── scripts/                # checkpoint.sh, restore.sh, dev_up.sh, lint.sh, seed_db.py
├── checkpoints/            # local-only recovery snapshots (gitignored)
│
├── PRD.md                  # What we're building
├── Architecture.md         # How it's built
├── rules.md                # Coding standards + AI agent rules
├── phases.md               # 10-phase build roadmap
├── design.md               # UI/UX design system
├── memory.md               # Live session state
├── PROGRESS.md             # Per-phase build ledger
└── CLAUDE.md               # AI agent onboarding
```

---

## Documentation index

| Doc | Read when… |
|---|---|
| [PRD.md](./PRD.md) | You want to know *what* we're building and *who* it's for. |
| [Architecture.md](./Architecture.md) | You want to know *how* it's built. |
| [rules.md](./rules.md) | You're writing or reviewing code. |
| [phases.md](./phases.md) | You want to know *what's next*. |
| [design.md](./design.md) | You're working on the frontend. |
| [memory.md](./memory.md) | You want to know the current session state. |
| [PROGRESS.md](./PROGRESS.md) | You want the build ledger and recovery points. |
| [CLAUDE.md](./CLAUDE.md) | You are an AI agent joining this repo. |

---

## Recovery / checkpoints

Every phase ends with a checkpoint. To roll back:

```bash
make restore TAG=cp-p0-end          # hard reset to that tag
./scripts/restore.sh                # interactive picker
./scripts/checkpoint.sh manual "before risky change"   # ad-hoc save
```

See [PROGRESS.md §5](./PROGRESS.md) for the full checkpoint system.

---

## Status

| Phase | Status |
|---|---|
| Foundation docs (PRD, Architecture, rules, phases, design, memory, PROGRESS, CLAUDE) | ✅ |
| P0 — Repository & Foundation Setup | ✅ |
| P1 — Database, Config, Logging, Health | ✅ (44 tests) |
| P2 — Dual-Ingestion Frame Extraction | ✅ (102 tests) |
| P3 — Offline DNA Clustering Engine | ⬜ **Next** |
| P4–P9 | ⬜ |

See [PROGRESS.md](./PROGRESS.md) for the live ledger.

---

## License

MIT. See [LICENSE](./LICENSE).
