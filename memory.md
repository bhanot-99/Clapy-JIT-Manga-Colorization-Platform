# Project Memory — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.2 — Phase 1 In Progress
> **Last Updated:** 2026-07-18

This file is the **live state tracker** for the project. The AI assistant updates it after every meaningful change. Humans read it to understand "where are we?" at a glance.

---

## 0. How to Use This File

- **AI updates it** after each non-trivial change.
- **Phase progress** is tracked with ⬜ (pending), 🟡 (in progress), ✅ (done).
- **"Currently working on"** is always kept fresh — it tells the next session where to resume.
- **Open issues** are tracked here, not in TODOs scattered across code.
- **Each session** appends a row to the **Session Log** with date, summary, and next steps.

---

## 1. Project Status

| Item | Status |
|---|---|
| Foundation docs (PRD, Architecture, rules, phases, design, memory) | ✅ Complete (v1.0, 2026-07-17) |
| Repository initialization | ✅ Complete |
| Backend skeleton (FastAPI, Poetry, ruff, mypy, pytest) | ✅ Complete |
| Frontend skeleton (Next.js 14, TS strict, Tailwind) | ✅ Complete |
| Infra (docker-compose: postgres, redis, prometheus, grafana) | ✅ Complete |
| Hello-world boot verified (backend + frontend) | ✅ Complete |
| **P1 config layer** (settings, db, redis, logging, security, models) | ✅ P1.1–P1.6 Done |
| Alembic migrations + health router + middleware | 🟡 P1.7–P1.15 In Progress |
| First working colorization | ⬜ Pending |
| MVP deployment | ⬜ Pending |

**Overall progress: Phase 0 ✅ complete · Phase 1 🟡 in progress (6/15 steps done)**

---

## 2. Phase Progress

| Phase | Title | Status | Notes |
|---|---|---|---|
| **P0** | Repository & Foundation Setup | ✅ Complete | Checkpoint: `cp-p0-end`. Boot verified, lint green, 2 tests passing. |
| **P1** | Database, Config, Logging, Health | 🟡 In Progress | P1.1–P1.6 done. **Next: P1.7 (Alembic).** |
| **P2** | Dual-Ingestion Frame Extraction | ⬜ Pending | Depends on P1. |
| **P3** | Offline DNA Clustering Engine | ⬜ Pending | Depends on P2. |
| **P4** | Core JIT Inference Wrapper | ⬜ Pending | Depends on P3. |
| **P5** | Task Queue, Priority Routing, & Lookahead | ⬜ Pending | Depends on P4. |
| **P6** | Caching, Delivery, & Observability | ⬜ Pending | Depends on P5. |
| **P7** | Frontend Foundation | ⬜ Pending | Can start after P1. |
| **P8** | Reader UX & Colorization Integration | ⬜ Pending | Depends on P5 + P6 + P7. |
| **P9** | Hardening, Polish, MVP Deployment | ⬜ Pending | Depends on all above. |

---

## 3. Currently Working On

> **This is the single most important field in this file.**
> The next AI session reads this FIRST to know where to resume.

**Active task:** Phase 1 — steps P1.7 → P1.15.

**Exactly resume here → P1.7 — Alembic init + first migration:**
```bash
source .venv/bin/activate
cd backend
alembic init migrations
# Then edit migrations/env.py to import Base from src.models
# Then: alembic revision --autogenerate -m "initial schema"
# Then: alembic upgrade head  (requires docker compose up)
```

**Remaining P1 steps after that:**
- **P1.8** — Wire `init_db()` + `init_redis()` into `src/main.py` lifespan; add CORS middleware
- **P1.9** — `src/routers/health.py` → `/health/live`, `/health/ready`, `/health/full` (DB + Redis checks)
- **P1.10** — `src/middleware/error_handler.py` — global exception → JSON response
- **P1.11** — `src/middleware/request_id.py` — inject `X-Request-ID` + structlog context var
- **P1.12** — `src/utils/exceptions.py` — full exception hierarchy
- **P1.13** — `src/utils/retry.py` — exponential backoff + jitter decorator
- **P1.14** — `src/utils/circuit_breaker.py` — simple state-machine circuit breaker
- **P1.15** — Tests: health endpoints, DB connection, logging shape

**Exit criteria:** `curl /health/full` → 200 with all checks green; Alembic migrate runs cleanly.

---

## 4. Completed Milestones

| Date | Milestone | Details |
|---|---|---|
| 2026-07-17 | Foundation docs created | All 6 root docs authored (PRD, Architecture, rules, phases, design, memory). |
| 2026-07-17 | **Phase 0 complete** | Backend skeleton, frontend skeleton, infra, Makefile, scripts. Boot verified. Lint green. Tests pass. Checkpoint `cp-p0-end` created. |
| 2026-07-18 | **P1.1–P1.6 complete** | Settings (full env), async DB engine, Redis pool, structlog JSON logging, JWT+API key security, 5 ORM models. Lint green. Tests still 2/2. Commit `9fbc04b`. |

---

## 5. Files in Progress

| File Path | Status | Notes |
|---|---|---|
| `backend/src/config/settings.py` | ✅ Done | Full env config for all phases |
| `backend/src/config/database.py` | ✅ Done | Lazy async engine, get_db(), init/close lifecycle |
| `backend/src/config/redis.py` | ✅ Done | Async pool, get_redis(), PING check |
| `backend/src/config/logging.py` | ✅ Done | Structlog JSON, idempotent, context var merge |
| `backend/src/config/security.py` | ✅ Done | JWT HS256, hmac API key, FastAPI deps |
| `backend/src/models/` (all 5) | ✅ Done | anime_metadata, anime_dna, reading_status, celery_jobs, audit_logs |
| `backend/migrations/` | ⬜ Next | Alembic init + first autogenerate migration |
| `backend/src/main.py` | ⬜ Next | Add lifespan DB/Redis wiring, CORS |
| `backend/src/routers/health.py` | ⬜ Next | /health/full with real checks |
| `backend/src/middleware/` | ⬜ Next | error_handler + request_id |
| `backend/src/utils/exceptions.py` | ⬜ Next | Full exception hierarchy |
| `backend/src/utils/retry.py` | ⬜ Next | Exp backoff + jitter |
| `backend/src/utils/circuit_breaker.py` | ⬜ Next | State-machine circuit breaker |

---

## 6. Open Issues & Decisions Needed

| # | Issue | Decided? | Action |
|---|---|---|---|
| 1 | Which GPU tier for dev? (RTX 4090 / A5000 / T4?) | ⬜ | User decision needed. |
| 2 | Cloud hosting choice for MVP (AWS / Vercel + Fly.io / Hetzner)? | ⬜ | Post-MVP. |
| 3 | Should we add a public B&W proxy (Cloudflare) at MVP or wait? | ⬜ | Affects P2. |
| 4 | S3 vs. Cloudflare R2 for LoRA storage? | ⬜ | Affects P3. |
| 5 | Auth provider: roll our own JWT or use Clerk/Auth0? | ⬜ | Affects P6. |
| 6 | Error tracking: Sentry vs. self-hosted? | ⬜ | Post-MVP. |
| 7 | Analytics: PostHog vs. Plausible? | ⬜ | Post-MVP. |

---

## 7. Architectural Decisions Made

| # | Decision | Rationale | Doc |
|---|---|---|---|
| ADR-0001 | FastAPI over Flask/Django | Async-native, Pydantic v2, auto OpenAPI. | Architecture.md §4.2 |
| ADR-0002 | Redis as Celery broker | Already required for cache; reduces infra. | Architecture.md §4.3 |
| ADR-0003 | Stateless API, stateful workers | Horizontal scaling; simpler ops. | Architecture.md §1 |
| ADR-0004 | WebP over JPEG for delivery | ~30% smaller for same quality. | Architecture.md §8 |
| ADR-0005 | Dark mode as default | Power-user tool, used at night. | design.md §2.5 |
| ADR-0006 | Sora + Inter font pairing | Geometric + neutral; matches brand voice. | design.md §3.1 |
| ADR-0007 | No 3rd-party UI library | Own the aesthetic. | design.md §7 |
| ADR-0008 | Native WebSocket, no socket.io | One less dep; native reconnect is enough. | rules.md §3.1 |
| ADR-0009 | All Celery tasks register in `celery_jobs` | DLQ + observability from day 1. | rules.md §4.1 A12 |
| ADR-0010 | MiniBatchKMeans (n=8) default | Memory-safe, fast convergence. | PRD.md §3.1 F-1.8 |
| ADR-0011 | Root `.venv` shared by backend | Single `pip install` workflow; Poetry for dep management only. | — |
| ADR-0012 | Lazy DB engine init (no import-time connection) | Tests can import config modules without a live database. | database.py |
| ADR-0013 | `asyncpg` as PostgreSQL async driver | Best performance for SQLAlchemy 2.0 async; native binary protocol. | database.py |

---

## 8. Session Log

| Date | Session Summary | Next Steps |
|---|---|---|
| 2026-07-17 | **Session 0 — Foundation.** Analyzed `Clapy_overview.md` and `Clapy_backend.md`. Authored 6 root docs (PRD, Architecture, rules, phases, design, memory). | Awaiting user approval of docs. Then begin Phase 0. |
| 2026-07-17 | **Session 1 — Phase 0.** Built backend + frontend skeletons, infra, Makefile, scripts. Boot verified, lint green, pytest 2/2. Checkpoint `cp-p0-end` pushed to GitHub. | Begin Phase 1. |
| 2026-07-18 | **Session 2 — Phase 1 (P1.1–P1.6).** Docker confirmed installed (v29.6.2). Installed `sqlalchemy`, `alembic`, `psycopg2-binary`, `redis`, `pyjwt`, `asyncpg`. Built: full settings, lazy async DB engine, Redis pool, expanded structlog logging, JWT+API key security, 5 ORM models (anime_metadata, anime_dna, reading_status, celery_jobs, audit_logs). All lint clean, 2/2 tests passing. Commit `9fbc04b`. | P1.7 — Alembic init + migration. Then P1.8–P1.15. |

---

## 9. External References

| Resource | URL | Notes |
|---|---|---|
| MangaDex API | https://api.mangadex.org | B&W manga pages. |
| Consumet API | https://api.consumet.org | Anime HLS streaming. |
| HuggingFace Diffusers | https://huggingface.co/docs/diffusers | SDXL + ControlNet. |
| MangaNinja (CVPR 2025) | TBD | Reference-guided colorization. |
| comic-text-detector | https://github.com/dmMaze/comic-text-detector | Speech bubble detection. |
| YOLOv8 (Ultralytics) | https://docs.ultralytics.com | Panel detection. |
| FastAPI | https://fastapi.tiangolo.com | Backend framework. |
| Next.js | https://nextjs.org/docs | Frontend framework. |

---

## 10. Definition of Done — Phase 1

When all of these are checked, Phase 1 is complete:

- [x] `src/config/settings.py` — pydantic-settings, all env vars.
- [x] `src/config/database.py` — async engine, pool, `get_db()`.
- [x] `src/config/redis.py` — async Redis pool.
- [x] `src/config/logging.py` — structlog + JSON, context vars.
- [x] `src/config/security.py` — JWT + API key.
- [x] SQLAlchemy models (5 tables).
- [ ] Alembic init + first migration.
- [ ] `src/main.py` — lifespan with DB/Redis boot, CORS middleware.
- [ ] `src/routers/health.py` — `/live`, `/ready`, `/full`.
- [ ] `src/middleware/error_handler.py` — global exception handler.
- [ ] `src/middleware/request_id.py` — correlation IDs.
- [ ] `src/utils/exceptions.py` — full hierarchy.
- [ ] `src/utils/retry.py` — exp backoff + jitter.
- [ ] `src/utils/circuit_breaker.py`.
- [ ] Tests: health, db connection, logging shape.

**6 / 15 done — 9 remaining.**

---

## 11. How to Update This File (for the AI)

After **every meaningful change** in a coding session, the AI must:

1. **Update the phase status** (⬜ → 🟡 → ✅).
2. **Update the "Currently working on"** section to reflect the new active task.
3. **Add a row to "Files in progress"** if a file is being edited.
4. **Append a row to the Session Log** at the end of the session.
5. **Resolve any open issues** that were closed in the session.
6. **Add any new architectural decisions** to §7.

> ⚠️ **Never delete history.** Mark things done; don't remove them.

---

*This file is the project's heartbeat. Keep it alive.*
