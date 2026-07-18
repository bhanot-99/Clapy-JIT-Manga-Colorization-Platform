# Current State — Neural Palette

> **Last Updated:** 2026-07-18 · **Active Phase:** P3 (next to start)

---

## 📊 Phase Overview

| Phase | Title | Status |
|---|---|---|
| **P0** | Repository & Foundation Setup | ✅ Complete (`cp-p0-end`) |
| **P1** | Database, Config, Logging, Health | ✅ Complete (`cp-p1-end`) |
| **P2** | Dual-Ingestion Frame Extraction | ✅ **Complete** (`cp-p2-end`) |
| **P3** | Offline DNA Clustering Engine | ⬜ **Next** |
| **P4** | Core JIT Inference Wrapper | ⬜ Pending |
| **P5** | Task Queue, Priority Routing & Lookahead | ⬜ Pending |
| **P6** | Caching, Delivery & Observability | ⬜ Pending |
| **P7** | Frontend Foundation | ⬜ Pending |
| **P8** | Reader UX & Colorization Integration | ⬜ Pending |
| **P9** | Hardening, Polish, MVP Deployment | ⬜ Pending |

---

## ✅ Phase 2 — Complete (All 11 steps done)

| Task | Status | File(s) |
|---|---|---|
| P2.1 — `VideoSourceStrategy` ABC + `LocalFileStrategy` + `APIStreamStrategy` | ✅ Done | `src/services/video_ingestion.py` |
| P2.2 — `LocalFrameExtractor` with psutil memory tracking | ✅ Done | `src/services/frame_extraction.py` |
| P2.3 — `HLSStreamExtractor` (FFmpeg bridge + timeout) | ✅ Done | `src/services/hls_stream_handler.py` |
| P2.4 — `FrameSamplingCalculator` + frozen `SamplingPlan` | ✅ Done | `src/services/frame_sampler.py` |
| P2.5 — `BatchCollector` — gzip-pickle batches + JSON manifest + `load_batch()` | ✅ Done | `src/services/batch_collector.py` |
| P2.6 — `FramePreprocessor` — BGR→RGB, 512×512 INTER_AREA, float32 normalize | ✅ Done | `src/services/frame_preprocessor.py` |
| P2.7 — `ConsumetClient` — async HLS fetcher + retry + circuit breaker + daily quota | ✅ Done | `src/services/consumet_client.py` |
| P2.8 — E2E smoke test: synthetic video → ≥10 batches on disk | ✅ Done | `tests/unit/test_pipeline_smoke.py` |
| P2.9 — `graceful_shutdown.py` — SIGTERM/SIGINT handlers, `ShutdownAwareIterator`, `safe_close`, `CloseMixin` | ✅ Done | `src/services/graceful_shutdown.py` |
| P2.10 — `StreamMetadataLogger` — structured log + JSON sidecar per run | ✅ Done | `src/services/stream_metadata_logger.py` |
| P2.11 — 40 targeted tests (stride, frame counts, cleanup, shutdown, metadata) | ✅ Done | `tests/unit/test_phase2_completion.py` |

**Test suite: 102 / 102 passing ✅**

---

## ✅ Everything Done So Far

### 📄 Foundation Docs (Root)
- `PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`, `PROGRESS.md`, `CLAUDE.md`, `README.md`, `.env.example` (30+ env vars)

### 🐍 Backend — Phase 0 skeleton
- `pyproject.toml` — Poetry, ruff, black, mypy strict, pytest-asyncio
- `src/main.py` — FastAPI app factory, `GET /`, `GET /health/live` (both working)
- Full `src/` directory tree scaffolded (celery_app, config, middleware, models, routers, schemas, services, utils, websocket)
- `tests/unit/test_health.py` — **2 tests passing ✅**

### 🐍 Backend — Phase 1 (P1.1–P1.15)
- **`src/config/settings.py`** — Full pydantic-settings: DB (sync+async), Redis, Celery, JWT, ML, S3, CORS, validated `app_env`/`log_level`
- **`src/config/database.py`** — Lazy async engine (asyncpg), `get_db()` with commit/rollback, sync engine for Alembic, `init_db()`/`close_db()`
- **`src/config/redis.py`** — Async connection pool, `get_redis()` dependency, PING smoke-test, `init_redis()`/`close_redis()`
- **`src/config/logging.py`** — Structlog JSON, context-var merge for request IDs, idempotent, custom processors, `reset_logging()` for tests
- **`src/config/security.py`** — JWT HS256 create/decode, `hmac.compare_digest` API key, `get_current_user_id()` + `require_api_key()` FastAPI deps
- **`src/models/`** — 5 ORM tables: `anime_metadata`, `anime_dna`, `reading_status`, `celery_jobs`, `audit_logs` + `TimestampMixin` + `UUIDPrimaryKeyMixin`
- **`migrations/`** — Alembic init + `001_initial_schema` migration
- **`src/main.py`** — lifespan DB/Redis boot wiring
- **`src/routers/health.py`** — `/health/full` with real DB + Redis checks
- **`src/middleware/error_handler.py`** — Global JSON error handler
- **`src/middleware/request_id.py`** — Request-ID injection
- **`src/utils/exceptions.py`** — Full exception hierarchy (15 classes)
- **`src/utils/retry.py`** — `retry_with_backoff` decorator (exp backoff + jitter)
- **`src/utils/circuit_breaker.py`** — 3-state circuit breaker (CLOSED/OPEN/HALF_OPEN)
- **44 unit tests passing ✅**

### 🐍 Backend — Phase 2 (P2.1–P2.11)
- **`src/services/video_ingestion.py`** — `VideoSourceStrategy` ABC + `LocalFileStrategy` (OpenCV) + `APIStreamStrategy` (FFmpeg HLS bridge)
- **`src/services/frame_extraction.py`** — `LocalFrameExtractor` with psutil memory tracking + `ExtractionStats`
- **`src/services/hls_stream_handler.py`** — `HLSStreamExtractor` with FFmpeg timeout + `HLSExtractionStats`
- **`src/services/frame_sampler.py`** — `FrameSamplingCalculator` + frozen `SamplingPlan` + `from_metadata()` factory
- **`src/services/batch_collector.py`** — `BatchCollector` with gzip-pickle batch files, JSON manifest, `load_batch()`, `cleanup()`, context manager
- **`src/services/frame_preprocessor.py`** — `FramePreprocessor`: BGR→RGB + 512×512 INTER_AREA resize + float32 normalize to [0,1]
- **`src/services/consumet_client.py`** — `ConsumetClient` async HTTP client: daily rate limiter + retry decorator + circuit breaker
- **`src/services/graceful_shutdown.py`** — SIGTERM/SIGINT handlers + `ShutdownAwareIterator` + `safe_close()` + `CloseMixin`
- **`src/services/stream_metadata_logger.py`** — `StreamMetadataLogger`: structured log + JSON sidecar + `from_extraction_stats()` factory
- **`tests/unit/test_pipeline_smoke.py`** — E2E smoke test with synthetic video
- **`tests/unit/test_phase2_completion.py`** — 40 targeted P2.11 tests
- Installed: `opencv-python-headless`, `psutil`
- **102 / 102 tests passing ✅**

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
- Commits on `main` · Tags: `cp-p0-end`, `cp-p1-end`, `cp-p2-end`
- Packages installed: `sqlalchemy`, `alembic`, `psycopg2-binary`, `redis`, `pyjwt`, `asyncpg`, `opencv-python-headless`, `psutil`, `httpx`, `structlog`, `ruff`

---

## 🚫 Still Pending

- Phase 3 — Offline DNA Clustering Engine (next)
- Phase 4 — Core JIT Inference Wrapper
- Phase 5 — Task Queue, Priority Routing & Lookahead
- Phase 6 — Caching, Delivery & Observability
- Phase 7 — Frontend Foundation
- Phase 8 — Reader UX & Colorization Integration
- Phase 9 — Hardening, Polish, MVP Deployment