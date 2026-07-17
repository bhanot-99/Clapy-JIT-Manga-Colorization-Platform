# Current State — Neural Palette

> **Last Updated:** 2026-07-18 · **Active Phase:** P1 (in progress)

---

## 📊 Phase Overview

| Phase | Title | Status |
|---|---|---|
| **P0** | Repository & Foundation Setup | ✅ Complete (`cp-p0-end`) |
| **P1** | Database, Config, Logging, Health | 🟡 **In Progress** (P1.1–P1.6 done) |
| **P2** | Dual-Ingestion Frame Extraction | ⬜ Pending |
| **P3** | Offline DNA Clustering Engine | ⬜ Pending |
| **P4** | Core JIT Inference Wrapper | ⬜ Pending |
| **P5** | Task Queue, Priority Routing & Lookahead | ⬜ Pending |
| **P6** | Caching, Delivery & Observability | ⬜ Pending |
| **P7** | Frontend Foundation | ⬜ Pending |
| **P8** | Reader UX & Colorization Integration | ⬜ Pending |
| **P9** | Hardening, Polish, MVP Deployment | ⬜ Pending |

---

## 🟡 Phase 1 — Task Tracker

| Task | Status | File(s) |
|---|---|---|
| P1.1 — `settings.py` full env config | ✅ Done | `src/config/settings.py` |
| P1.2 — `database.py` async engine + `get_db()` | ✅ Done | `src/config/database.py` |
| P1.3 — `redis.py` async pool + `get_redis()` | ✅ Done | `src/config/redis.py` |
| P1.4 — `logging.py` structlog JSON expanded | ✅ Done | `src/config/logging.py` |
| P1.5 — `security.py` JWT + API key | ✅ Done | `src/config/security.py` |
| P1.6 — SQLAlchemy models (5 tables) | ✅ Done | `src/models/` |
| P1.7 — Alembic init + first migration | ⬜ Next | `migrations/` |
| P1.8 — `main.py` lifespan wiring (DB + Redis boot) | ⬜ | `src/main.py` |
| P1.9 — `/health/full` router | ⬜ | `src/routers/health.py` |
| P1.10 — Global error handler middleware | ⬜ | `src/middleware/error_handler.py` |
| P1.11 — Request-ID middleware | ⬜ | `src/middleware/request_id.py` |
| P1.12 — Exception hierarchy | ⬜ | `src/utils/exceptions.py` |
| P1.13 — Retry util (exp backoff + jitter) | ⬜ | `src/utils/retry.py` |
| P1.14 — Circuit breaker util | ⬜ | `src/utils/circuit_breaker.py` |
| P1.15 — Tests (health, DB conn, logging shape) | ⬜ | `tests/unit/` |

---

## ✅ Everything Done So Far

### 📄 Foundation Docs (Root)
- `PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`, `PROGRESS.md`, `CLAUDE.md`, `README.md`, `.env.example` (30+ env vars)

### 🐍 Backend — Phase 0 skeleton
- `pyproject.toml` — Poetry, ruff, black, mypy strict, pytest-asyncio
- `src/main.py` — FastAPI app factory, `GET /`, `GET /health/live` (both working)
- Full `src/` directory tree scaffolded (celery_app, config, middleware, models, routers, schemas, services, utils, websocket)
- `tests/unit/test_health.py` — **2 tests passing ✅**

### 🐍 Backend — Phase 1 (P1.1–P1.6)
- **`src/config/settings.py`** — Full pydantic-settings: DB (sync+async), Redis, Celery, JWT, ML, S3, CORS, validated `app_env`/`log_level`
- **`src/config/database.py`** — Lazy async engine (asyncpg), `get_db()` with commit/rollback, sync engine for Alembic, `init_db()`/`close_db()`
- **`src/config/redis.py`** — Async connection pool, `get_redis()` dependency, PING smoke-test, `init_redis()`/`close_redis()`
- **`src/config/logging.py`** — Structlog JSON, context-var merge for request IDs, idempotent, custom processors, `reset_logging()` for tests
- **`src/config/security.py`** — JWT HS256 create/decode, `hmac.compare_digest` API key, `get_current_user_id()` + `require_api_key()` FastAPI deps
- **`src/models/anime_metadata.py`** — Catalog table: mal_id, title, synopsis, dna_ready flag
- **`src/models/anime_dna.py`** — Visual DNA: JSONB centroids, LoRA path, quality score, version counter
- **`src/models/reading_status.py`** — Per-user reading progress, unique on (user_id, manga_id)
- **`src/models/celery_jobs.py`** — Full DLQ table: task status, JSONB args/result, retry tracking, timing
- **`src/models/audit_logs.py`** — Immutable append-only audit trail with JSONB payload
- **`src/models/base.py`** — `TimestampMixin` (created_at/updated_at), `UUIDPrimaryKeyMixin`

### ⚛️ Frontend — Phase 0
- Next.js 14 App Router, TypeScript strict, Tailwind CSS with full design token system
- `globals.css` — dark/light CSS vars, skeleton shimmer animation
- `layout.tsx` — fonts, SEO metadata, dark mode default
- `page.tsx` — hello-world landing page
- `next build` → ✅ compiled successfully (4/4 static pages)

### 🐳 Infra
- `docker-compose.yml` — postgres:15, redis:7, pgadmin, prometheus, grafana (all with healthchecks)
- `infra/monitoring/prometheus.yml` — scrape config stub

### 🛠️ Scripts & Root
- `scripts/checkpoint.sh`, `restore.sh`, `dev_up.sh`, `lint.sh`, `seed_db.py`
- `Makefile` — full dev, lint, test, checkpoint targets

### 🔒 Git / GitHub
- **6 commits** on `main` · Latest: `9fbc04b`
- Tag `cp-p0-end` pushed · Local checkpoint tarball (136 KB)
- Packages installed: `sqlalchemy`, `alembic`, `psycopg2-binary`, `redis`, `pyjwt`, `asyncpg`, `ruff`, `black`

---

## 🚫 Still Pending

- Alembic migrations (P1.7)
- `/health/full` endpoint with real DB + Redis checks (P1.8–P1.9)
- Middleware: error handler, request-ID (P1.10–P1.11)
- Utils: exceptions, retry, circuit breaker (P1.12–P1.14)
- Phase 1 tests (P1.15)
- All of Phases 2–9