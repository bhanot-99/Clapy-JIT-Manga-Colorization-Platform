# Project Memory — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.1 — Phase 0 Complete
> **Last Updated:** 2026-07-17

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
| First working colorization | ⬜ Pending |
| MVP deployment | ⬜ Pending |

**Overall progress: 1 / 10 phases complete (Phase 0 ✅).**

---

## 2. Phase Progress

| Phase | Title | Status | Notes |
|---|---|---|---|
| **P0** | Repository & Foundation Setup | ✅ Complete | Checkpoint: `cp-p0-end`. Backend + frontend boot verified; lint green; 2 tests passing. |
| **P1** | Database, Config, Logging, Health | ⬜ Pending | **Start here next.** Depends on P0. |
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

**Active task:** ✅ Phase 0 complete. Ready to begin **Phase 1**.

**Next concrete action — Phase 1 — Database, Config, Logging, Health:**
1. `src/config/settings.py` — pydantic-settings, all env vars.
2. `src/config/database.py` — SQLAlchemy engine, pool, `get_db()`.
3. `src/config/redis.py` — async Redis pool.
4. `src/config/logging.py` — structlog + JSON (already stubbed, expand).
5. `src/config/security.py` — JWT + API key.
6. SQLAlchemy models (5 tables: users, anime, chapters, pages, celery_jobs).
7. Alembic init + first migration.
8. `src/main.py` — add CORS, request-id middleware, lifespan DB/Redis boot.
9. `src/routers/health.py` — `/live`, `/ready`, `/full`.
10. `src/middleware/error_handler.py` + `request_id.py`.
11. `src/utils/exceptions.py`, `retry.py`, `circuit_breaker.py`.
12. Tests: health, db connection, logging shape.

**Exit criteria:** `curl /health/full` returns 200 with all checks green; Alembic migrate runs cleanly.

---

## 4. Completed Milestones

| Date | Milestone | Details |
|---|---|---|
| 2026-07-17 | Foundation docs created | All 6 root docs authored (PRD, Architecture, rules, phases, design, memory). |
| 2026-07-17 | **Phase 0 complete** | Backend skeleton, frontend skeleton, infra, Makefile, scripts. Boot verified. Lint green. Tests pass. Checkpoint `cp-p0-end` created. |

---

## 5. Files in Progress

| File Path | Status | Notes |
|---|---|---|
| *(none — P0 complete, P1 not yet started)* | — | Begin P1 next session. |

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
| ADR-0011 | Root `.venv` shared by backend | Single `pip install -e .` workflow; Poetry used for deps management only. | — |

---

## 8. Session Log

| Date | Session Summary | Next Steps |
|---|---|---|
| 2026-07-17 | **Session 0 — Foundation.** Analyzed `Clapy_overview.md` and `Clapy_backend.md`. Authored 6 root docs (PRD, Architecture, rules, phases, design, memory). Project codename confirmed as **Neural Palette**; working directory is `CLAPY`. | Awaiting user approval of docs. Then begin Phase 0. |
| 2026-07-17 | **Session 1 — Phase 0.** Built backend skeleton (Poetry, FastAPI hello-world, ruff/black/mypy/pytest). Built frontend skeleton (Next.js 14, TS strict, Tailwind). Scaffolded infra (docker-compose). Created Makefile, scripts. Verified boot: backend serves `/` and `/health/live`; `pytest` 2/2 passed; `next build` compiled successfully; `ruff + black` lint green after format pass. Updated PROGRESS.md + memory.md. Created checkpoint `cp-p0-end`. | Begin **Phase 1** — Database, Config, Logging, Health. |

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

## 10. Definition of Done — Phase 0

When all of these are checked, Phase 0 is complete:

- [x] `backend/` directory exists with Poetry-managed `pyproject.toml`.
- [x] `frontend/` directory exists with Next.js 14 + TS strict + Tailwind.
- [x] `infra/docker-compose.yml` brings up postgres + redis + prometheus + grafana.
- [x] `Makefile` (or `scripts/dev_up.sh`) starts everything with one command.
- [x] `make lint` passes on a hello-world FastAPI route.
- [x] `make test` runs an empty pytest suite green.
- [x] `README.md` documents the quickstart.
- [x] `.env.example` enumerates every env var.
- [x] All 6 root docs committed.
- [x] `memory.md` updated to mark P0 complete.

✅ **Phase 0 is DONE.**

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
