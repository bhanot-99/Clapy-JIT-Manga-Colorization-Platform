# Project Progress — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Repo:** `bhanot-99/Clapy-JIT-Manga-Colorization-Platform`
> **Status:** Phase 1 🟡 In Progress
> **Last Updated:** 2026-07-18

This file is the **single source of truth for build progress**. It is updated after every meaningful change. The companion `memory.md` is the per-session working state; this file is the per-**build-unit** ledger.

**Companion files**
- `memory.md` — session log, "currently working on", open issues.
- `phases.md` — what to build in each phase (the recipe).
- `checkpoints/` — timestamped, restorable snapshots (see §5 below).

---

## 1. Status Snapshot

| Item | State |
|---|---|
| Foundation docs (6 root files + CLAUDE.md) | ✅ Complete |
| Git repo initialized, remote configured | ✅ Complete |
| **P0** — Repository & Foundation Setup | ✅ **Complete** |
| P1 — Database, Config, Logging, Health | 🟡 **In Progress** (P1.1-P1.6) |
| P2 — Dual-Ingestion Frame Extraction | ⬜ |
| P3 — Offline DNA Clustering Engine | ⬜ |
| P4 — Core JIT Inference Wrapper | ⬜ |
| P5 — Task Queue, Priority Routing, & Lookahead | ⬜ |
| P6 — Caching, Delivery, & Observability | ⬜ |
| P7 — Frontend Foundation | ⬜ |
| P8 — Reader UX & Colorization Integration | ⬜ |
| P9 — Hardening, Polish, MVP Deployment | ⬜ |

**Overall:** 1 / 10 phases complete · **Next checkpoint target:** `cp-p1-end`

---

## 2. Phase Status Ledger

Status icons: ⬜ pending · 🟡 in progress · ✅ complete · ⚠️ blocked · 🔁 rolled back

| Phase | Title | Status | Started | Completed | Checkpoint Tag | Notes |
|---|---|---|---|---|---|---|
| — | Foundation docs | ✅ | 2026-07-17 | 2026-07-17 | (already in git) | PRD, Architecture, rules, phases, design, memory, CLAUDE.md. |
| P0 | Repository & Foundation Setup | ✅ | 2026-07-17 | 2026-07-17 | `cp-p0-end` | Backend + frontend boot verified; lint green; tests pass. |
| P1 | Database, Config, Logging, Health | 🟡 | 2026-07-18 | — | `cp-p1-end` | P1.1-P1.6 done. Next: P1.7 (Alembic). |
| P2 | Dual-Ingestion Frame Extraction | ⬜ | — | — | `cp-p2-end` | Depends on P1. |
| P3 | Offline DNA Clustering Engine | ⬜ | — | — | `cp-p3-end` | Depends on P2. |
| P4 | Core JIT Inference Wrapper | ⬜ | — | — | `cp-p4-end` | Depends on P3. |
| P5 | Task Queue, Priority Routing, & Lookahead | ⬜ | — | — | `cp-p5-end` | Depends on P4. |
| P6 | Caching, Delivery, & Observability | ⬜ | — | — | `cp-p6-end` | Depends on P5. |
| P7 | Frontend Foundation | ⬜ | — | — | `cp-p7-end` | Can start after P1. |
| P8 | Reader UX & Colorization Integration | ⬜ | — | — | `cp-p8-end` | Depends on P5+P6+P7. |
| P9 | Hardening, Polish, MVP Deployment | ⬜ | — | — | `cp-p9-end` (MVP) | Final. |

---

## 3. In-Progress Tasks (drill-down)

> When a phase is 🟡, list the step-level sub-tasks here so the next session can resume precisely.

**Phase 1 — Database, Config, Logging, Health**

| Step | Task | Status |
|---|---|---|
| P1.1 | `settings.py` (env config) | ✅ Done |
| P1.2 | `database.py` (lazy async engine) | ✅ Done |
| P1.3 | `redis.py` (async pool) | ✅ Done |
| P1.4 | `logging.py` (structlog JSON) | ✅ Done |
| P1.5 | `security.py` (JWT + API key) | ✅ Done |
| P1.6 | SQLAlchemy Models (5 tables) | ✅ Done |
| P1.7 | Alembic init + first migration | ⬜ Next |
| P1.8 | `main.py` lifespan wiring | ⬜ |
| P1.9 | `/health/full` router | ⬜ |
| P1.10 | Global error handler middleware | ⬜ |
| P1.11 | Request-ID middleware | ⬜ |
| P1.12 | Exception hierarchy | ⬜ |
| P1.13 | Retry util (exp backoff + jitter) | ⬜ |
| P1.14 | Circuit breaker util | ⬜ |
| P1.15 | Phase 1 Tests | ⬜ |

---

## 4. Completed Work Log

Chronological. Most recent first.

### 2026-07-18 — Phase 1 (P1.1-P1.6) complete

- **P1.1** `src/config/settings.py` configured with full env blocks (DB, Redis, Celery, JWT, ML, S3).
- **P1.2** `src/config/database.py` created with lazy async SQLAlchemy engine (asyncpg) and sync engine for Alembic.
- **P1.3** `src/config/redis.py` created with async connection pool.
- **P1.4** `src/config/logging.py` expanded with structlog JSON, idempotent setup, context var merge.
- **P1.5** `src/config/security.py` created with JWT HS256 create/decode, hmac API key check.
- **P1.6** 5 ORM models created (`anime_metadata`, `anime_dna`, `reading_status`, `celery_jobs`, `audit_logs`).
- Docker verified (v29.6.2); packages installed: `sqlalchemy`, `alembic`, `psycopg2-binary`, `redis`, `pyjwt`, `asyncpg`.
- Commit: `9fbc04b`.

### 2026-07-17 — Phase 0 complete

- **P0.1** `backend/` skeleton created: Poetry + `pyproject.toml`, ruff, black, mypy, pytest config; `src/` directory tree (celery_app, config, middleware, models, routers, schemas, services, utils, websocket).
- **P0.2** `frontend/` skeleton created: Next.js 14 App Router, TypeScript strict, Tailwind CSS, ESLint, Prettier, Vitest, Playwright. `node_modules` installed.
- **P0.3** `infra/docker-compose.yml` scaffolded: postgres, redis, prometheus, grafana, pgadmin services.
- **P0.4** `infra/monitoring/` prometheus config and grafana provisioning stubs added.
- **P0.5** `Makefile` with `make dev-backend`, `make dev-frontend`, `make lint`, `make test`, `make checkpoint` etc.
- **P0.6** `scripts/` created: `checkpoint.sh`, `restore.sh`, `dev_up.sh`, `lint.sh`, `seed_db.py`.
- **P0.7** Boot verified:
  - Backend: `uvicorn src.main:app` boots; `GET /` → 200 `{"status":"operational"}`; `GET /health/live` → 200 `{"status":"alive"}`; `pytest` → **2 passed**.
  - Frontend: `next build` → **✓ Compiled successfully**; static pages generated (4/4).
  - Lint: `ruff check` → all checks passed; `black --check` → all files clean after format pass.
- **P0.8** PROGRESS.md + memory.md updated; committed; pushed; `cp-p0-end` checkpoint created.

### 2026-07-17 — Foundation laid

- Authored 6 root docs: `PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`.
- Initialized git, configured remote `https://github.com/bhanot-99/Clapy-JIT-Manga-Colorization-Platform.git`.
- First commit `9504948` — "docs: initialize project foundation".
- Pushed to GitHub via `gh` CLI.
- Authored `CLAUDE.md` for AI agent onboarding (commit `731959a`).
- Authored `PROGRESS.md` and the checkpoint system (`scripts/checkpoint.sh`, `scripts/restore.sh`).

---

## 5. Checkpoint System

### 5.1 What a checkpoint is

A checkpoint is a **restorable snapshot** of the working tree, captured at the end of a phase (or on demand). It consists of:

1. A **git tag** in the form `cp-<phase>-end` (e.g. `cp-p0-end`) or `cp-manual-<timestamp>` for ad-hoc saves.
2. A **manifest** at `checkpoints/<tag>.json` describing what was captured, what was excluded, and a short human summary.
3. A **tarball** at `checkpoints/<tag>.tar.gz` containing a working-tree snapshot (everything in the repo *except* `node_modules/`, `__pycache__/`, `.venv/`, `checkpoints/` itself, and anything in `.gitignore`). Tarballs are intentionally **not** committed to git — they're local recovery artifacts.

### 5.2 Where checkpoints live

- **Git tags:** remote (pushed to GitHub for cross-machine recovery).
- **Manifests + tarballs:** local only (`checkpoints/` is gitignored).
- To restore on a fresh clone: pull tags, then re-run the same scripts/commands to rebuild the tarball side.

### 5.3 How to create a checkpoint

```bash
./scripts/checkpoint.sh p0           # tag = cp-p0-end
./scripts/checkpoint.sh p0 "scaffold + first FastAPI route"   # with note
./scripts/checkpoint.sh manual "before risky refactor"        # ad-hoc
```

The script will: verify a clean working tree → commit any pending changes (with the note as the commit message) → tag the commit → write a manifest → create a tarball → print a one-line summary.

### 5.4 How to roll back to a checkpoint

```bash
./scripts/restore.sh                 # interactive: lists all tags
./scripts/restore.sh cp-p0-end       # roll back to that tag
./scripts/restore.sh cp-p0-end --hard  # also wipe uncommitted + untracked
```

The script will: show what will change → confirm → `git reset --hard <tag>` → restore any uncommitted local files the tarball captured → print a diff summary of what was undone.

> **Note:** Restore moves HEAD. If you've pushed commits to `main` since the checkpoint and want a clean re-push, run `git push --force-with-lease` after the restore (script will warn you).

### 5.5 Recovery decision tree

| Symptom | Action |
|---|---|
| Uncommitted edit broke something, want to discard | `git restore .` or `./scripts/restore.sh <last-tag> --hard` |
| Last few commits broke something, want to undo | `./scripts/restore.sh <last-good-tag>` |
| Need to inspect what changed since a checkpoint | `git diff <tag>..HEAD` |
| Working tree is fine, just want a save point | `./scripts/checkpoint.sh manual "<note>"` |
| Need to compare two phases | `git diff cp-p1-end cp-p2-end` |

### 5.6 What is NOT captured

- Local virtualenvs (`.venv/`, `node_modules/`) — reinstall with `poetry install` / `pnpm install`.
- Database volumes — back those up via `docker compose` snapshots if needed (Phase 1+).
- LoRA weights under any `models/` or `weights/` dir once they exist — these are large and should live in S3, not the repo.

---

## 6. Risks & Decisions Pending

| # | Item | Decided? | Affects |
|---|---|---|---|
| 1 | GPU tier for dev (RTX 4090 / A5000 / T4?) | ⬜ | P4+ |
| 2 | Cloud hosting for MVP (AWS / Fly.io / Hetzner?) | ⬜ | P9 |
| 3 | B&W proxy: Cloudflare or S3+CloudFront? | ⬜ | P2 |
| 4 | LoRA storage: S3 or Cloudflare R2? | ⬜ | P3 |
| 5 | Auth provider: roll our own JWT or Clerk/Auth0? | ⬜ | P6 |
| 6 | Error tracking: Sentry vs self-hosted? | ⬜ | P9 |
| 7 | Analytics: PostHog vs Plausible? | ⬜ | P9 |

---

## 7. How to Update This File

The AI agent updates `PROGRESS.md` after each meaningful change:

1. Flip the relevant phase icon in §2 when state changes.
2. Add a row to §3 with sub-tasks when starting a phase (🟡).
3. Add an entry to §4 when a phase completes (✅).
4. Mention the checkpoint tag in the commit message so it shows in `git log`.
5. Re-shuffle the "next phase" pointer in §1.

**Never delete history.** Mark rolled-back phases as 🔁 in §2 and add a note in §4 explaining why.

---

*This file + `checkpoints/` are the project's safety net. Use them.*
