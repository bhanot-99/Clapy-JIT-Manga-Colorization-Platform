# Architecture — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.0 — Foundation
> **Last Updated:** July 2026
> **Audience:** Engineers, ML researchers, DevOps

---

## 1. Architecture Philosophy

Neural Palette is built on five non-negotiable principles:

1. **Stateless at the edge.** The API server holds no per-user state. State lives in Redis (cache) and PostgreSQL (truth).
2. **O(1) data footprint.** We store ~10 MB of *style math* per series, not gigabytes of *pixels*.
3. **Compute over storage.** GPU workers do the work at read time; the cache TTLs out cold content for free.
4. **Human-paced buffering.** Inference is slow; users are slow. We exploit the gap.
5. **Fail open, not closed.** Every failure mode has a graceful fallback (CPU, reduced steps, original B&W, cached proxy).

---

## 2. High-Level System Diagram

```
┌──────────────────────────────────────────────────────────────────────┐
│                         FRONTEND (Next.js SPA)                        │
│   React · Tailwind · WebSocket Client · Lazy Loading · Skeleton UX   │
└─────────────────────────────┬────────────────────────────────────────┘
                              │ HTTPS / WSS
┌─────────────────────────────▼────────────────────────────────────────┐
│                      API LAYER — FastAPI                              │
│   Async REST · WebSocket Server · JWT auth · Rate limit middleware  │
└──┬──────────────────────────────────┬─────────────────────────────────┘
   │ REST                             │ WS push
   │                                  │
┌──▼──────────────────┐    ┌─────────▼──────────┐    ┌────────────────┐
│  Redis (hot cache)  │    │  Celery (queues)   │    │  PostgreSQL    │
│  colorized WebP TTL │    │  HIGH · LOW · DLQ  │    │  metadata · DNA│
│  7-day TTL          │    │  EXTRACTION        │    │  jobs · audit  │
└─────────────────────┘    └─────────┬──────────┘    └────────────────┘
                                     │ GPU jobs
                              ┌──────▼───────┐
                              │ GPU Workers  │
                              │ SDXL+CN+LoRA │
                              │ YOLOv8+IP-Ad │
                              │ FFT+OCR      │
                              └──────┬───────┘
                                     │ WebP
                              ┌──────▼───────┐
                              │ Redis cache  │
                              └──────────────┘

External:  MangaDex (B&W) ◄── Cloudflare/S3 proxy (30d)
External:  Consumet (HLS)  ◄── FFmpeg sampler (offline)
```

---

## 3. Request Lifecycle (Colorize Chapter 5)

```
T=0s   User clicks "Read Ch.5"
       └── GET /api/manga/{id}/chapter/5
       └── FastAPI checks Redis: "bluelock:ch5:colorized:*"
            ├── HIT  → return all colorized WebP URLs instantly
            └── MISS → continue ↓

T=0.1s Fetch B&W pages
       └── Cloudflare/S3 proxy (30-day TTL)
            ├── HIT  → bytes
            └── MISS → MangaDex API → cache 30d → bytes

T=0.2s Stream B&W pages to browser
       └── Browser shows skeleton + "Colorizing..." badge
       └── WebSocket connection opens

T=0.3s Push chapter-5 pages to HIGH PRIORITY Celery queue
       └── GPU worker picks up page 1
            ├── Load style_vector.json from PostgreSQL
            ├── YOLOv8 panel detection
            ├── OCR text masking
            ├── FFT screentone filter
            ├── ControlNet + LoRA inference
            └── Encode WebP → Redis SETEX (7d)

T=3s   WebSocket event → browser
       └── DOM <img src> swap to colorized WebP (CSS transition)

T=3.1s Trigger LOOKAHEAD
       └── Push ch 6–10 to LOW PRIORITY queue (30% GPU)

T=3min User finishes ch.5
       └── ch.6 is fully colorized in Redis
       └── "Next Chapter" = instant
```

---

## 4. Tech Stack (Complete)

### 4.1 Frontend

| Layer | Technology | Why |
|---|---|---|
| Framework | **Next.js 14+ (App Router)** | SSR + ISR for catalog pages; SPA for reader. |
| Language | **TypeScript 5+** | Type safety for WebSocket payloads. |
| UI | **React 18** | Concurrent rendering; smooth DOM updates. |
| Styling | **Tailwind CSS 3.4+** | Utility-first, fast iteration. |
| State | **Zustand** (UI) + **TanStack Query** (server) | Lightweight; no Redux ceremony. |
| WebSocket | **Native `WebSocket` + reconnecting client** | No socket.io overhead. |
| Image | **Next/Image** with custom loader | Progressive JPEG / WebP serving. |
| Build | **Turbopack / Webpack 5** | Fast dev + prod builds. |

### 4.2 Backend

| Layer | Technology | Why |
|---|---|---|
| API | **FastAPI 0.104+** | Async-native; Pydantic v2; auto OpenAPI. |
| Language | **Python 3.10+** | ML ecosystem dominance. |
| Task queue | **Celery 5.3+** | Battle-tested; supports priorities + DLQ. |
| Broker | **Redis 7** | Already needed for cache; doubles as broker. |
| ORM | **SQLAlchemy 2.0+** | Type-safe queries; async support. |
| Migrations | **Alembic 1.12+** | Version-controlled schema. |
| WebSocket | **FastAPI native** | No separate server. |
| Validation | **Pydantic v2** | Single source of truth for I/O schemas. |

### 4.3 Data Layer

| Store | Technology | Use |
|---|---|---|
| Hot cache | **Redis 7** | Colorized WebP (7d TTL), session, Celery broker. |
| Truth | **PostgreSQL 15** | Style vectors, job registry, audit logs, user progress. |
| Object | **S3 / Cloudflare R2** | B&W proxy cache (30d), LoRA weight backup. |
| Search (future) | **Meilisearch** | Manga search; full-text on title/synopsis. |

### 4.4 ML / AI

| Component | Technology | Role |
|---|---|---|
| Base diffusion | **SDXL** (`stabilityai/stable-diffusion-xl-base-1.0`) | Colorization engine. |
| Lineart lock | **ControlNet (lineart)** | `lllyasviel/sd-controlnet-lineart` |
| Panel detector | **YOLOv8m** (Manga109 fine-tune) | Panel bounding boxes. |
| Text masker | **Tesseract** (via `pytesseract`) | Speech bubble detection. |
| Reference attention | **IP-Adapter** | Cross-panel color consistency. |
| Cross-frame | **MangaNinja** (CVPR 2025) | Dual-UNet + patch shuffle. |
| Palette extraction | **scikit-learn MiniBatchKMeans** | 8-cluster color DNA. |
| LoRA training | **PEFT + diffusers** | `~50–100 MB .safetensors` |
| Image processing | **OpenCV 4.8+** | FFT, resize, format conversion. |
| DL framework | **PyTorch 2.0+** | All training + inference. |

### 4.5 Infra & DevOps

| Layer | Technology |
|---|---|
| Containerization | **Docker** + **docker-compose** |
| Local stack | Postgres · Redis · Prometheus · Grafana · pgAdmin |
| CI/CD (future) | GitHub Actions |
| Hosting (prod, future) | AWS EC2 (GPU `g5.xlarge`) + ElastiCache + RDS |
| Reverse proxy (future) | Nginx + Cloudflare |
| Monitoring | **Prometheus** + **Grafana** |
| Logging | **structlog** (JSON) → stdout (12-factor) |
| Tracing (opt-in) | **OpenTelemetry** (gated by env var) |

### 4.6 What We Will NOT Use (and why)

| Library | Why Not |
|---|---|
| **Flask** | Async story is poor; FastAPI wins. |
| **Django** | Too monolithic; we want stateless. |
| **MongoDB** | Our data is highly relational; PostgreSQL is the right tool. |
| **socket.io** | Native WebSocket is enough; one less dep. |
| **Redis Pub/Sub as primary bus** | We need *durability*; Celery gives us that. |
| **Boto3 SDK direct** for everything | Wrap in `src/services/s3_backup.py` for testability. |

---

## 5. Folder & File Structure

This is the **canonical** layout. Every PR must respect it.

```
CLAPY/
├── PRD.md                          # Product Requirements
├── Architecture.md                 # ← you are here
├── rules.md                        # AI / coding boundaries
├── phases.md                       # Build phases
├── design.md                       # UI/UX design system
├── memory.md                       # Live state tracker
│
├── backend/                        # FastAPI service
│   ├── pyproject.toml              # Poetry deps
│   ├── poetry.lock
│   ├── .env.example
│   ├── .env.local
│   ├── alembic.ini
│   ├── docker-compose.yml          # Local infra (postgres, redis, prom, grafana)
│   ├── Dockerfile
│   │
│   ├── migrations/                 # Alembic
│   │   ├── env.py
│   │   └── versions/
│   │       └── 001_initial_schema.py
│   │
│   ├── src/
│   │   ├── __init__.py
│   │   ├── main.py                 # FastAPI app factory + lifespan
│   │   │
│   │   ├── config/                 # Configuration modules
│   │   │   ├── __init__.py
│   │   │   ├── settings.py         # pydantic-settings (env-driven)
│   │   │   ├── database.py         # engine, SessionLocal, get_db()
│   │   │   ├── logging.py          # structlog setup
│   │   │   ├── celery.py           # Celery app
│   │   │   ├── redis.py            # Redis pool
│   │   │   └── security.py         # JWT + API key
│   │   │
│   │   ├── models/                 # SQLAlchemy ORM
│   │   │   ├── __init__.py
│   │   │   ├── base.py             # DeclarativeBase
│   │   │   ├── anime_metadata.py
│   │   │   ├── anime_dna.py
│   │   │   ├── reading_status.py
│   │   │   ├── celery_job.py
│   │   │   └── audit_log.py
│   │   │
│   │   ├── schemas/                # Pydantic I/O models
│   │   │   ├── __init__.py
│   │   │   ├── manga.py
│   │   │   ├── chapter.py
│   │   │   ├── dna.py
│   │   │   └── common.py
│   │   │
│   │   ├── routers/                # FastAPI routers
│   │   │   ├── __init__.py
│   │   │   ├── health.py
│   │   │   ├── manga.py
│   │   │   ├── chapter.py          # /chapter/{n}/page/{m}
│   │   │   ├── websocket.py
│   │   │   └── admin.py            # Admin-only ops
│   │   │
│   │   ├── services/               # Business logic
│   │   │   ├── __init__.py
│   │   │   ├── video_ingestion.py  # Strategy: Local / API
│   │   │   ├── frame_extraction.py
│   │   │   ├── hls_stream_handler.py
│   │   │   ├── frame_sampler.py
│   │   │   ├── batch_collector.py
│   │   │   ├── frame_preprocessor.py
│   │   │   ├── color_clustering.py  # MiniBatchKMeans
│   │   │   ├── dna_extractor.py
│   │   │   ├── dna_serializer.py
│   │   │   ├── dna_persistence.py
│   │   │   ├── lora_trainer.py
│   │   │   ├── s3_backup.py
│   │   │   ├── inference_pipeline.py
│   │   │   ├── model_loader.py
│   │   │   ├── gpu_monitor.py
│   │   │   ├── panel_detection.py
│   │   │   ├── text_protection.py
│   │   │   ├── screentone_filter.py
│   │   │   ├── conditioning.py
│   │   │   ├── diffusion_inference.py
│   │   │   ├── page_assembly.py
│   │   │   ├── image_encoder.py
│   │   │   ├── cache_manager.py
│   │   │   ├── lookahead_engine.py
│   │   │   ├── consumet_client.py
│   │   │   └── mangadex_client.py
│   │   │
│   │   ├── celery_app/             # Celery tasks
│   │   │   ├── __init__.py
│   │   │   ├── tasks/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── dna_extraction.py
│   │   │   │   ├── colorization.py
│   │   │   │   ├── lookahead.py
│   │   │   │   └── housekeeping.py
│   │   │   └── beat_schedule.py
│   │   │
│   │   ├── middleware/             # Cross-cutting
│   │   │   ├── __init__.py
│   │   │   ├── auth.py
│   │   │   ├── rate_limit.py
│   │   │   ├── request_id.py
│   │   │   └── error_handler.py
│   │   │
│   │   ├── utils/                  # Pure helpers
│   │   │   ├── __init__.py
│   │   │   ├── retry.py            # exp backoff + jitter
│   │   │   ├── circuit_breaker.py
│   │   │   ├── hashing.py
│   │   │   └── timing.py
│   │   │
│   │   └── websocket/              # WS connection manager
│   │       ├── __init__.py
│   │       └── connection_manager.py
│   │
│   └── tests/
│       ├── conftest.py
│       ├── unit/
│       ├── integration/
│       └── fixtures/
│
├── frontend/                       # Next.js app
│   ├── package.json
│   ├── tsconfig.json
│   ├── next.config.js
│   ├── tailwind.config.ts
│   ├── postcss.config.js
│   ├── .env.example
│   ├── public/
│   ├── src/
│   │   ├── app/                    # App Router
│   │   │   ├── layout.tsx
│   │   │   ├── page.tsx            # Landing
│   │   │   ├── catalog/
│   │   │   │   └── page.tsx
│   │   │   ├── manga/[id]/
│   │   │   │   └── page.tsx
│   │   │   └── read/[id]/[chapter]/
│   │   │       └── page.tsx        # Reader
│   │   ├── components/
│   │   │   ├── ui/                 # Design system primitives
│   │   │   │   ├── Button.tsx
│   │   │   │   ├── Card.tsx
│   │   │   │   └── ...
│   │   │   ├── reader/
│   │   │   │   ├── PageView.tsx
│   │   │   │   ├── SkeletonPage.tsx
│   │   │   │   └── LookaheadIndicator.tsx
│   │   │   ├── catalog/
│   │   │   │   ├── MangaCard.tsx
│   │   │   │   └── SearchBar.tsx
│   │   │   └── layout/
│   │   │       ├── Header.tsx
│   │   │       └── Footer.tsx
│   │   ├── lib/
│   │   │   ├── api.ts              # Fetch wrapper
│   │   │   ├── websocket.ts        # WS client
│   │   │   └── store.ts            # Zustand
│   │   ├── hooks/
│   │   │   ├── useWebSocket.ts
│   │   │   ├── useColorizedPage.ts
│   │   │   └── useReadingProgress.ts
│   │   ├── styles/
│   │   │   └── globals.css         # Tailwind + custom
│   │   └── types/
│   │       └── api.ts              # Mirror backend schemas
│   └── tests/
│       ├── unit/
│       └── e2e/                    # Playwright
│
├── infra/                          # Infrastructure-as-code (future)
│   ├── terraform/
│   ├── k8s/
│   └── monitoring/
│       ├── prometheus.yml
│       └── grafana-dashboards/
│
└── scripts/                        # Repo-level scripts
    ├── seed_db.py
    ├── dev_up.sh
    └── lint.sh
```

### 5.1 Key Conventions

- **Backend:** every service module is a class with explicit dependencies injected via constructor. No global singletons except `engine`, `celery_app`, `redis_pool`.
- **Frontend:** colocate components by feature (`reader/`, `catalog/`, `layout/`); primitives in `ui/`.
- **Tests live next to code** (preferred) or in `tests/` (integration only).
- **No circular imports.** `routers → services → models`; never the reverse.
- **All `__init__.py` files are explicit re-exports**, no wildcard `*`.

---

## 6. Database Schema (Authoritative)

```sql
-- anime_metadata
CREATE TABLE anime_metadata (
    id SERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL UNIQUE,
    total_episodes INTEGER NOT NULL CHECK (total_episodes > 0),
    source_api VARCHAR(50) NOT NULL,
    external_id VARCHAR(100),
    cover_url TEXT,
    synopsis TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_anime_title ON anime_metadata(title);
CREATE INDEX idx_anime_source ON anime_metadata(source_api);

-- anime_dna
CREATE TABLE anime_dna (
    id SERIAL PRIMARY KEY,
    anime_id INTEGER NOT NULL REFERENCES anime_metadata(id) ON DELETE CASCADE,
    color_palette_json JSONB NOT NULL,
    lora_path VARCHAR(500),
    extraction_status VARCHAR(50) DEFAULT 'pending'
        CHECK (extraction_status IN ('pending','processing','completed','failed')),
    extraction_error TEXT,
    extracted_at TIMESTAMP,
    file_size_bytes INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_dna_anime_id ON anime_dna(anime_id);
CREATE INDEX idx_dna_status ON anime_dna(extraction_status);

-- reading_status
CREATE TABLE reading_status (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(100) NOT NULL,
    manga_id INTEGER NOT NULL,
    chapter_num INTEGER NOT NULL CHECK (chapter_num > 0),
    page_num INTEGER NOT NULL DEFAULT 1 CHECK (page_num > 0),
    last_read TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    lookahead_hint VARCHAR(50),
    device_type VARCHAR(50),
    UNIQUE(user_id, manga_id)
);
CREATE INDEX idx_reading_user ON reading_status(user_id);
CREATE INDEX idx_reading_manga ON reading_status(manga_id);

-- celery_jobs
CREATE TABLE celery_jobs (
    id SERIAL PRIMARY KEY,
    task_id VARCHAR(100) NOT NULL UNIQUE,
    manga_id INTEGER NOT NULL,
    chapter_num INTEGER NOT NULL,
    page_num INTEGER NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','started','success','retry','failed')),
    priority VARCHAR(20) DEFAULT 'low' CHECK (priority IN ('high','low')),
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    failed_reason TEXT
);
CREATE INDEX idx_job_task_id ON celery_jobs(task_id);
CREATE INDEX idx_job_status ON celery_jobs(status);
CREATE INDEX idx_job_manga_chapter ON celery_jobs(manga_id, chapter_num);

-- audit_logs
CREATE TABLE audit_logs (
    id SERIAL PRIMARY KEY,
    event_type VARCHAR(100) NOT NULL,
    user_id VARCHAR(100),
    resource_id VARCHAR(100),
    resource_type VARCHAR(50),
    status VARCHAR(50),
    error_message TEXT,
    metadata JSONB,
    http_status_code INTEGER,
    duration_ms INTEGER,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_audit_event_type ON audit_logs(event_type);
CREATE INDEX idx_audit_timestamp ON audit_logs(timestamp);
CREATE INDEX idx_audit_user_id ON audit_logs(user_id);
CREATE INDEX idx_audit_resource ON audit_logs(resource_type, resource_id);
```

---

## 7. Queue Strategy

| Queue | Priority | Concurrency | Contents | TTL |
|---|---|---|---|---|
| `high` | 9 | 70% of GPU workers | Current chapter, active page | None |
| `low` | 5 | 30% of GPU workers | Lookahead ch N+1 → N+5 | 1 h |
| `extraction` | 1 | Off-peak only | Anime DNA extraction | 12 h |
| `dlq` (DB-backed) | — | — | Failed jobs persisted to `celery_jobs` | Forever |

---

## 8. Caching Strategy

| Cache | Key | TTL | Invalidation |
|---|---|---|---|
| Colorized WebP | `np:color:{anime}:ch{n}:p{m}` | 7 days | Manual purge on DNA update. |
| B&W proxy | `np:bw:{manga}:ch{n}:p{m}` (S3) | 30 days | TTL only. |
| Anime metadata | `np:meta:anime:{id}` | 1 h | On update. |
| User progress | `np:user:{user_id}:progress` | 24 h | On read event. |
| Style vector | In-process LRU | Session | Reload on worker restart. |

---

## 9. Observability Plan

- **Metrics (Prometheus):**
  - `gpu_memory_used_bytes` (Gauge)
  - `gpu_memory_reserved_bytes` (Gauge)
  - `inference_duration_seconds` (Histogram, buckets 1/5/10/30/60/120)
  - `cache_hits_total` / `cache_misses_total` (Counter)
  - `queue_depth{queue=...}` (Gauge, scraped from Celery)
  - `api_requests_total{path,status}` (Counter)
  - `external_api_calls_total{service,result}` (Counter)
- **Logs:** JSON, stdout, with `request_id`, `task_id`, `user_id` correlation.
- **Traces:** OpenTelemetry, gated by `ENABLE_DISTRIBUTED_TRACING`.
- **Dashboards:** Pre-built Grafana JSON in `infra/monitoring/grafana-dashboards/`.

---

## 10. Security Model

- All API endpoints behind **JWT** (Authorization: Bearer) or **API key** (`X-API-Key`).
- WebSocket connections authenticate via short-lived token in query string.
- Secrets only in env vars (`.env.local` never committed).
- CORS allowlist (no `*` in non-dev).
- Rate limit: `60 req/min` per user, `5 req/s` per IP, `slowapi`-backed.
- S3 IAM role — no long-lived keys.
- MangaDex: User-Agent set; respect robots.txt.

---

## 11. Deployment Targets (Future)

| Stage | Target | Notes |
|---|---|---|
| Local | Docker Compose | Postgres + Redis + Prom + Grafana + app. |
| Staging | Single EC2 `g5.xlarge` | 1 GPU, 16 GB VRAM. |
| Prod | EC2 ASG + ElastiCache + RDS + S3 | 2+ GPU nodes, ALB in front. |

---

## 12. Architectural Decision Records (ADR)

ADRs live in `/docs/adr/`. Each new architectural decision gets one. The first four are:

- **ADR-0001** — FastAPI over Flask/Django.
- **ADR-0002** — Redis as Celery broker.
- **ADR-0003** — Stateless API, stateful workers.
- **ADR-0004** — WebP over JPEG for delivery.

---

*This document is the source of truth for system design. Update before any structural change.*
