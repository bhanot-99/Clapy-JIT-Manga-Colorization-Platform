# Clapy

> **Color arrives in a blink.**
> Stateless AI middleware that colorizes black-and-white manga in real time, using pre-extracted "Visual DNA" from anime adaptations.

[![Status](https://img.shields.io/badge/status-live%20demo%20(frontend)-brightgreen)](#status)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python%203.12-009688)](./backend/)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2016%20%2B%20TS-000000)](./frontend/)
[![License](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

---

## What is this?

Clapy pulls raw black-and-white manga pages from MangaDex, applies pre-extracted "Visual DNA" — color palettes and LoRA style vectors derived from a manga's own anime adaptation — and streams colorized output back to the reader via WebSocket, pre-colorizing the next few chapters ahead of time so a page turn never means staring at a spinner.

**The core idea:** most long-running manga already have an anime adaptation, and that anime is already colored by people who made the same creative calls the manga's own studio would make. Instead of hand-painting or hallucinating color, Clapy extracts that decision-making once per series (a few hundred KB of clustered color centroids + a LoRA weight file — style *math*, not pixels) and applies it live, per page, as a cheap JIT inference step.

```
Traditional:  1.2 GB of pre-colored pages per manga × 10,000 series = ~12 TB of CDN cost
Clapy:        ~10 MB of style math per series        × 10,000 series = ~100 GB total
```

## What actually works today

This is a real, running application — not a mockup:

- **Real accounts.** Google OAuth (PKCE), a real `users` table, JWT sessions.
- **Real catalog.** Browse, search, and manga detail all read live from MangaDex — no mock data. Viewing a title auto-adds it to your Library.
- **Real reader.** Opening a chapter resolves real MangaDex pages, dispatches real Celery colorization jobs, pre-colorizes the next few chapters in the background, and pushes finished pages to the browser over a live WebSocket — the full request lifecycle Architecture.md specifies, live-verified against real Postgres/Redis/MangaDex/a real Celery worker.
- **Real hardening.** Security headers, dependency CVE fixes, a 100-concurrent-reader load test (found and fixed 2 real bugs), a GPU-OOM fail-open stress test, stacked per-IP + per-user rate limiting, tested Postgres backup/restore, disaster-recovery runbooks, and a zero-violation automated accessibility audit (axe-core, WCAG 2.1 A/AA) across every public route.
- **Real observability.** Prometheus + Grafana dashboards, structured JSON logging with request-id correlation across the API/worker process boundary, opt-in OpenTelemetry tracing.
- **A public docs site** at `/docs` (overview, architecture, API reference, operations) and a demo seed script that warms 5 real MangaDex titles with 3 chapters each.

- **Real Visual DNA.** The extraction half of the core idea now genuinely runs: real anime episodes → 4,590 sampled frames → a 16-colour palette persisted as a real `anime_dna` row with its `style_vector.json`, produced by the actual Celery task rather than a test harness. Running it on real footage for the first time immediately exposed a serious clustering bug that 285 passing tests and a schema validator had both missed — the palette was being fixed by the first batch alone and came out near-black. Fixed, and verified against an independently computed reference.

**What's still missing:** colorization itself. Real SDXL/ControlNet/LoRA/YOLOv8 weights have never been run against a real GPU in any environment this project has developed in — every stage of the inference pipeline is real code, verified end-to-end with the actual fail-open retry/fallback logic, just never against real multi-GB model downloads on real hardware. **No colorized page exists yet.** Every real chapter open today dispatches a genuine colorization job that correctly fails at "no GPU" and falls back to the original black-and-white page — the system's own fail-open design working exactly as intended, not a bug being papered over.

Whether anime-derived colour actually produces a page a reader would prefer to black-and-white is therefore still an open question, and the roadmap treats it as one: the next phase is structured as an explicit go/no-go gate with a possible negative result, not as an implementation task.

## Live demo

**Not currently deployed.** The frontend was previously hosted on Vercel's free tier; that project was removed while the frontend is finished, and will be redeployed afterwards. Run it locally with the steps below in the meantime.

When it was deployed it ran in mock-data mode: the backend isn't deployed (see below), so the site used the same realistic mock catalog/reader data the frontend has always had as its offline-development fallback, rather than pointing at an unreachable `localhost` backend. Every UI interaction was real; the data behind it was fixture data on that deployment specifically.

The backend is intentionally not deployed. Meaningful colorization needs a real GPU host, and a CPU-only staging box would only prove the API boots, not that the product works — not worth running a paid server for. See `docs/RUNBOOK.md` §12 for the reasoning.

---

## Quickstart (local dev)

### Prerequisites
- Docker (Postgres, Redis, Prometheus, Grafana)
- Python 3.12 + [Poetry](https://python-poetry.org/) (`backend/`)
- Node.js 18.17+ (`frontend/`)

### The fast path — one command

```bash
./scripts/run_all.sh
```

Brings up Postgres + Redis, runs migrations, starts the backend (`:8000`), a Celery worker, and the frontend (`:3000`). Stop with `./scripts/stop_all.sh`.

Then populate some real demo data:

```bash
make seed-db     # 5 real MangaDex titles, 3 chapters warmed each
```

Open http://localhost:3000. Sign in with Google, or continue as a guest to browse the real catalog.

### Piece by piece

```bash
make dev-up              # postgres, redis, prometheus, grafana, pgadmin
make dev-backend          # FastAPI on :8000
make dev-worker-high      # Celery worker, `high` queue
make dev-worker-low       # Celery worker, `low` queue (lookahead)
make dev-frontend         # Next.js on :3000
```

Or the Poetry-native flow, if you'd rather not go through `make`:

```bash
cd backend
poetry install
docker compose -f ../infra/docker-compose.yml up -d postgres redis
poetry run alembic upgrade head
poetry run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

- **API docs:** http://localhost:8000/docs
- **Health:** http://localhost:8000/health/full
- **Docs site:** http://localhost:3000/docs

### Quality gates

```bash
# Backend
cd backend && poetry run pytest && poetry run ruff check src tests && poetry run mypy src

# Frontend
cd frontend && npm run typecheck && npm run lint && npm test && npm run test:e2e
```

352 backend tests, 10 frontend unit tests, 11 e2e tests (including a zero-violation accessibility audit) — all green as of the current commit.

---

## Project layout

```
CLAPY/
├── backend/          FastAPI + Celery (Poetry-managed, backend/.venv is canonical)
├── frontend/          Next.js 16 (App Router, TS strict) — full app incl. a public /docs site
├── infra/              docker-compose (postgres, redis, prometheus, grafana, pgadmin)
├── scripts/             run_all.sh/stop_all.sh, seed_db.py, db_backup.sh/db_restore.sh, load_test.py
├── docs/                 RUNBOOK.md (operations), openapi.json (generated)
└── checkpoints/           recovery snapshot manifests (tarballs gitignored)
```

> The planning/state-tracking docs referenced in this project's build history (`PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`) are maintained locally but are **intentionally gitignored** — none exist in a fresh clone. This README and `docs/RUNBOOK.md` are the build-state summaries that are actually committed.

---

## Documentation

| Doc | Read when… |
|---|---|
| `/docs` (running app) | You want the public-facing overview, architecture, and API reference. |
| [docs/PORTFOLIO.md](./docs/PORTFOLIO.md) | You want the build write-up — what got built, what hardening actually found, what's honestly still missing. Also live at `/docs/write-up`. |
| [docs/RUNBOOK.md](./docs/RUNBOOK.md) | You're operating a running instance — health checks, rate limits, backup/restore, disaster recovery, deployment. |
| [backend/README.md](./backend/README.md) | You're setting up or running the backend. |
| [frontend/README.md](./frontend/README.md) | You're setting up or running the frontend. |

---

## Status

| Phase | Status |
|---|---|
| P0 — Repository & Foundation Setup | ✅ |
| P1 — Database, Config, Logging, Health | ✅ |
| P2 — Dual-Ingestion Frame Extraction | ✅ |
| P3 — Offline DNA Clustering Engine | ✅ (live-verified against real Postgres + Redis) |
| P4 — Core JIT Inference Wrapper | ✅ (real SDXL/YOLOv8 weights never run against a real GPU — see above) |
| P5 — Task Queue, Priority Routing & Lookahead | ✅ |
| P6 — Caching, Delivery & Observability | ✅ |
| P7 — Frontend Foundation | ✅ |
| P8 — Reader UX & Colorization Integration | ✅ (live-verified against real Postgres/Redis/a real MangaDex title/a real Celery worker) |
| P9 — Real Accounts, Real Catalog & Library | ✅ (real Google OAuth, real MangaDex catalog, real Library) |
| P10 — Hardening, Polish, MVP Deployment | 🟡 **Nearly done** — security review, load testing, GPU-OOM stress test, cache tuning, backup/restore, disaster recovery, per-user rate limiting, demo seed script, docs site, onboarding polish, accessibility audit, and frontend deployment all done; analytics/error-tracking are wired and code-complete but opt-in, waiting on a free PostHog/Sentry signup to actually turn on |
| P11 — Unblock: GPU Access & a Lawful Frame Source | 🟡 **Nearly done** — frame source settled (video files the user owns, via the existing `LocalFileStrategy`), pilot series confirmed readable on MangaDex, the pirated-stream ingestion path retired, and the OpenCV headless build reclaimed. Remaining: actually provisioning a free GPU |
| P12 — First Real Visual DNA Extraction | 🟡 **Done through 12.6** — real frames, real palette, one real `anime_dna` row produced by the real Celery task, registered in `celery_jobs` |
| P13 — First Real Colorized Page (**go / no-go gate**) | ⬜ The project's central unvalidated assumption. Downloads real weights, trains one real LoRA, colorizes one page, then judges honestly whether it's worth building on |
| P14 — GPU-Backed Deployment | ⬜ Only if P13 says go |
| P15 — Deferred Debt & Streaming Completion | ⬜ Independent of the above; parallelizable |

403 backend tests, 10 frontend unit tests, 11 e2e tests passing.

---

## License

MIT. See [LICENSE](./LICENSE).
