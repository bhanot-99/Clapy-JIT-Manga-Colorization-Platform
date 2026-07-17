# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## Project Identity

- **Product name:** Neural Palette
- **Working directory / repo:** CLAPY / `Clapy-JIT-Manga-Colorization-Platform`
- **One-liner:** Stateless AI middleware that colorizes black-and-white manga in real time using pre-extracted "Visual DNA" from anime adaptations, served via WebSocket lookahead streaming.
- **Status:** Greenfield. Repo contains only the 6 foundation docs (no code yet). Build begins at Phase 0.

---

## Canonical Docs (read these first, in this order)

The project is documented in full at the repo root. Do not duplicate their content in this file — read them directly.

| Doc | Purpose | When to consult |
|---|---|---|
| `memory.md` | **Live state tracker** — phase progress, "currently working on", session log, open issues. | **Start of every session.** Update after every meaningful change. |
| `PRD.md` | Product vision, target users, feature list (F-1.1 … F-5.8), KPIs, risks, glossary. | Before any feature work — find the F-ID, then implement. |
| `Architecture.md` | System diagram, full tech stack, folder structure, DB schema, queue/cache strategies, ADRs. | Before any structural decision or new top-level dir. |
| `rules.md` | Coding standards, error handling, banned libraries, **AI agent "MUST/MUST NOT" rules**, standard snippets. | Before writing any code. The 15+15 rules in §4 are a contract. |
| `phases.md` | 10-phase build roadmap (P0–P9) with step-level deliverables and exit criteria. | To know what to build next. |
| `design.md` | Color tokens, typography (Sora/Inter/JetBrains Mono), spacing, motion, component library, layouts. | Before any frontend work. |

The two `Clapy_*.md` files in the root are the **original input specifications** — historical, do not edit.

---

## Common Commands

> The repo is greenfield. Commands below assume Phase 0 scaffolding has completed; if directories don't exist yet, jump to **Current Status** below.

### Local dev (planned for P0)

```bash
# Bring up local infra (postgres, redis, prometheus, grafana)
docker compose -f infra/docker-compose.yml up -d

# Backend (Poetry)
cd backend
poetry install
poetry run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

# Backend Celery worker
cd backend
poetry run celery -A src.config.celery.celery_app worker -Q high,low,extraction -l info

# Celery beat (scheduler)
cd backend
poetry run celery -A src.config.celery.celery_app beat -l info

# Frontend (pnpm)
cd frontend
pnpm install
pnpm dev

# Migrations
cd backend
poetry run alembic upgrade head
poetry run alembic revision --autogenerate -m "describe change"
```

### Quality gates

```bash
# Backend
cd backend
poetry run ruff check src tests
poetry run black --check src tests
poetry run mypy src
poetry run pytest                                    # full suite
poetry run pytest tests/unit/services/test_foo.py   # single file
poetry run pytest -k "test_name"                    # single test
poetry run pytest --cov=src --cov-report=term-missing

# Frontend
cd frontend
pnpm lint
pnpm typecheck
pnpm test                                            # Vitest
pnpm test:e2e                                        # Playwright
```

### Git workflow

```bash
git status
git add <files>
git commit -m "feat: short summary"          # Conventional Commits
git push
gh pr create                                    # if working on a branch
```

Conventional prefixes: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`.

---

## Big-Picture Architecture

Three layers, two external dependencies, one guiding principle: **be a calculator, not a hard drive**.

```
┌─────────────────────────────────────────────────────┐
│  Frontend (Next.js 14, App Router, TS strict)      │
│  Reader page does B&W → colorized swap via WS push  │
└──────────────────┬──────────────────────────────────┘
                   │ HTTPS / WSS
┌──────────────────▼──────────────────────────────────┐
│  FastAPI backend (stateless)                         │
│  REST + WebSocket · JWT/API-key auth · rate limit   │
└──┬───────────────────────────────┬──────────────────┘
   │                               │
┌──▼──────────┐               ┌────▼────────┐
│  Redis       │               │  Celery     │
│  color cache │               │  HIGH/LOW/  │
│  + broker    │               │  EXTR/DLQ   │
└──────────────┘               └────┬────────┘
                                    │ GPU jobs
                              ┌─────▼──────┐
                              │ GPU workers│
                              │ SDXL+CN+   │
                              │ LoRA+YOLO  │
                              └─────┬──────┘
                                    │
                              ┌─────▼──────┐
                              │  Redis     │
                              │  cache TTL │
                              └────────────┘

External: MangaDex (B&W) ◄── S3/Cloudflare proxy (30d)
External: Consumet (HLS)  ◄── FFmpeg sampler (offline only)
```

### Key architectural invariants

1. **Stateless API.** No per-user state in process memory — all state is in Redis (cache) and PostgreSQL (truth). API replicas are interchangeable.
2. **O(1) data footprint.** Per-series footprint is ~10 MB of *style math* (color JSON + LoRA weights), not gigabytes of *pixels*. No copyrighted image content is ever hosted.
3. **Human-paced lookahead.** AI inference is slow (3–15 s/page); users are slower. The system pre-colorizes N+1 to N+5 chapters at low priority so chapter transitions feel instant.
4. **Fail open.** Every failure path has a graceful fallback: GPU OOM → reduced steps → CPU → B&W passthrough. The user always sees a page.
5. **Determinism.** Diffusion seeds are derived from `md5(anime_id:chapter:page:panel)` so re-runs of the same page are bit-identical — essential for cache key stability.

### Backend service layers (canonical structure)

```
routers/        → HTTP translation only; no business logic
services/       → business logic; classes with injected dependencies
models/         → SQLAlchemy ORM tables
schemas/        → Pydantic I/O models (single source of truth for API contracts)
celery_app/     → task definitions; every task must register in celery_jobs
middleware/     → cross-cutting (auth, rate limit, request_id, error handler)
config/         → settings, db engine, redis pool, celery app, logging
utils/          → retry, circuit breaker, hashing, timing
```

Forbidden: business logic in routers, raw SQL, `print()`, bare `except:`, `time.sleep()` in async, hardcoded URLs/secrets.

### Data model (5 tables, all in PostgreSQL)

- `anime_metadata` — series catalog.
- `anime_dna` — extracted color palette JSON + LoRA path.
- `reading_status` — per-user chapter/page progress.
- `celery_jobs` — every Celery task is persisted here (enables DLQ + observability).
- `audit_logs` — every significant event (api_request, dna_extraction, inference_complete, cache_hit, error, gpu_alert).

### Queue priority

| Queue | Contents | GPU share |
|---|---|---|
| `high` | Current chapter, active pages | 70% |
| `low` | Lookahead chapters (N+1 to N+5) | 30% |
| `extraction` | DNA extraction cron | off-peak only |
| `dlq` (DB-backed) | Tasks exceeding `max_retries` | n/a |

---

## Current Status (as of 2026-07-17)

| Phase | Status |
|---|---|
| Foundation docs (PRD, Architecture, rules, phases, design, memory) | ✅ Complete, committed to `main` |
| **P0 — Repository & Foundation Setup** | ⬜ **Next to start** — scaffold `backend/`, `frontend/`, `infra/`, `scripts/` |
| P1–P9 | ⬜ Pending |

When the user says "begin Phase N", read `phases.md` for that phase's step list, then implement step-by-step, updating `memory.md` after each meaningful change.

---

## Hard Rules for AI Agents (see rules.md §4 for full list)

These are non-negotiable. Restated briefly here so the most important ones are visible without context-loading:

- **A2** Update `memory.md` after every meaningful change (especially "Currently working on").
- **A3** Stay within `Architecture.md`. If a request requires changing it, ask first.
- **A8** Use only approved libraries. If a task seems to need a banned one, ask first.
- **A12** All Celery tasks must register in `celery_jobs` table.
- **A13** All external HTTP calls must go through `retry.py` + `circuit_breaker.py`. No raw `httpx.get` in business logic.
- **A15** All new DB tables require an Alembic migration. No `Base.metadata.create_all()`.
- **B5** No business logic in routers.
- **B10** Never edit `PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md` without explicit permission (only `memory.md` is updated freely as a state tracker).
- **B14** No scope expansion. Fix the panel detector ≠ refactor the inference pipeline.

When in doubt: ask. The cost of asking is one question; the cost of guessing is a broken architecture.
