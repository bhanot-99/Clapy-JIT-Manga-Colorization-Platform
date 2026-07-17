# Build Phases — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.0 — Foundation
> **Last Updated:** July 2026

The build is broken into **9 sequential phases**. Each phase is a vertical slice that delivers a usable increment. Do not skip phases; later phases depend on earlier ones.

---

## Phase 0 — Repository & Foundation Setup

**Goal:** Empty repo becomes a runnable, lintable, documented skeleton.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 0.1 | Initialize git repo, branch protection on `main`. | — |
| 0.2 | Generate `backend/` (Poetry), `frontend/` (pnpm), `infra/`, `scripts/`. | — |
| 0.3 | Author all 6 root docs (`PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md`). | — |
| 0.4 | Create `docker-compose.yml` (postgres, redis, prometheus, grafana, pgadmin). | F-1.1 |
| 0.5 | Backend: `pyproject.toml`, `ruff`, `mypy`, `black`, `pytest` config. | — |
| 0.6 | Frontend: `package.json`, `tsconfig`, `tailwind`, `eslint`, `prettier`. | — |
| 0.7 | CI: GitHub Actions `lint.yml` and `test.yml` (when ready). | — |
| 0.8 | `.env.example` with all keys documented. | — |
| 0.9 | `README.md` with quickstart. | — |
| 0.10 | `Makefile` (or `scripts/dev_up.sh`) for one-command startup. | — |

**Exit criteria:** `make dev` brings up postgres + redis + FastAPI + Next.js; `make lint` passes.

---

## Phase 1 — Database, Config, Logging, Health

**Goal:** Backend boots, connects to DB+Redis, exposes health probes.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 1.1 | `src/config/settings.py` — pydantic-settings, all env vars. | — |
| 1.2 | `src/config/database.py` — engine, pool, `get_db()`. | F-1.5 |
| 1.3 | `src/config/redis.py` — async Redis pool. | — |
| 1.4 | `src/config/logging.py` — structlog + JSON. | F-4.6 |
| 1.5 | `src/config/security.py` — JWT + API key. | F-4.9 |
| 1.6 | SQLAlchemy models (5 tables). | F-1.1 → F-1.5 |
| 1.7 | Alembic init + first migration. | — |
| 1.8 | `src/main.py` — FastAPI app, CORS, request-id middleware, lifespan. | F-1.14 |
| 1.9 | `src/routers/health.py` — `/live`, `/ready`, `/full`. | F-1.14 |
| 1.10 | `src/middleware/error_handler.py` — global exception handler. | F-4.6 |
| 1.11 | `src/middleware/request_id.py` — correlation IDs. | F-4.6 |
| 1.12 | `src/utils/exceptions.py` — full hierarchy. | — |
| 1.13 | `src/utils/retry.py` — exp backoff + jitter. | F-1.13 |
| 1.14 | `src/utils/circuit_breaker.py`. | F-4.8 |
| 1.15 | Tests: health, db connection, logging shape. | — |

**Exit criteria:** `curl /health/full` returns 200 with all checks green; Alembic migrate runs cleanly.

---

## Phase 2 — Dual-Ingestion Frame Extraction Pipeline

**Goal:** Backend can pull frames from local files or HLS streams, batched.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 2.1 | `src/services/video_ingestion.py` — `VideoSourceStrategy` ABC + `LocalFileStrategy` + `APIStreamStrategy`. | F-1.6 |
| 2.2 | `src/services/frame_extraction.py` — `LocalFrameExtractor`. | F-1.6 |
| 2.3 | `src/services/hls_stream_handler.py` — `HLSStreamExtractor` with FFmpeg bridge + timeout. | F-1.6 |
| 2.4 | `src/services/frame_sampler.py` — `FrameSamplingCalculator`. | F-1.6 |
| 2.5 | `src/services/batch_collector.py` — disk-pickled batch persistence. | F-1.6 |
| 2.6 | `src/services/frame_preprocessor.py` — BGR→RGB, resize, normalize. | F-1.7 |
| 2.7 | `src/services/consumet_client.py` — HLS URL fetcher with rate limit + circuit breaker. | F-1.6, F-4.8 |
| 2.8 | End-to-end smoke test: 1 local video → 10 batches on disk. | — |
| 2.9 | Graceful termination in all `close()` paths. | F-1.6 |
| 2.10 | Stream metadata logger (memory, duration, FPS). | F-1.6 |
| 2.11 | Tests: frame counts, stride calculation, cleanup. | — |

**Exit criteria:** Can extract 100 frames from a 24-fps video in batches; no memory leak; cleanup verified.

---

## Phase 3 — Offline DNA Clustering Engine

**Goal:** Produce a `style_vector.json` per anime from sampled frames.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 3.1 | `src/services/color_clustering.py` — `ColorPaletteClustering` (MiniBatchKMeans, n=8). | F-1.8 |
| 3.2 | `src/services/dna_extractor.py` — full pipeline with OOM guard (auto-reduces clusters at 8 GB). | F-1.8 |
| 3.3 | `src/services/dna_serializer.py` — Pydantic `DNAMetadata` schema, JSON serialize. | F-1.9 |
| 3.4 | `src/services/dna_persistence.py` — save to `anime_dna` table. | F-1.11 |
| 3.5 | Centroid validation (bounds + NaN). | F-1.9 |
| 3.6 | `src/services/lora_trainer.py` — SDXL + PEFT fine-tune (opt-in). | F-1.10 |
| 3.7 | `src/services/s3_backup.py` — LoRA mirror to S3. | F-1.11 |
| 3.8 | `src/celery_app/tasks/dna_extraction.py` — `extract_dna_batch` task with retries. | F-1.12 |
| 3.9 | `src/celery_app/beat_schedule.py` — daily cron (5 episodes). | F-1.12 |
| 3.10 | Audit log on every extraction. | F-1.5 |
| 3.11 | Tests: clustering convergence, JSON schema, DB persistence. | — |

**Exit criteria:** One full anime → 1 row in `anime_dna` + 1 `.safetensors` in S3; `style_vector.json` valid.

---

## Phase 4 — Core JIT Inference Wrapper

**Goal:** A single B&W page can be colorized end-to-end.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 4.1 | `src/services/model_loader.py` — SDXL, ControlNet, YOLOv8 with CPU fallback. | F-2.2 |
| 4.2 | `src/services/gpu_monitor.py` — Prometheus gauges + thresholds. | F-2.3 |
| 4.3 | `src/services/inference_pipeline.py` — state machine. | F-2.1 |
| 4.4 | `src/services/panel_detection.py` — YOLOv8 segmenter. | F-2.4 |
| 4.5 | `src/services/text_protection.py` — Tesseract masker. | F-2.5 |
| 4.6 | `src/services/screentone_filter.py` — FFT defogger. | F-2.6 |
| 4.7 | `src/services/conditioning.py` — token merger (lineart + LoRA + IP-Adapter). | F-2.7 |
| 4.8 | `src/services/diffusion_inference.py` — deterministic seeds, OOM retry. | F-2.8 |
| 4.9 | `src/services/page_assembly.py` — reassembly + unsharp mask. | F-2.9 |
| 4.10 | `src/services/image_encoder.py` — WebP encoder. | F-2.10 |
| 4.11 | `src/services/mangadex_client.py` — B&W page fetcher. | F-4.2 |
| 4.12 | Partial failure recovery (3 retries, then B&W fallback). | F-2.11 |
| 4.13 | Audit log on every inference. | F-1.5 |
| 4.14 | Tests: each stage independently, full pipeline on 1 page. | — |

**Exit criteria:** One B&W page → one colorized WebP, with text preserved and consistent palette.

---

## Phase 5 — Task Queue, Priority Routing, & Lookahead

**Goal:** Celery is wired up, queues have priority, lookahead fires automatically.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 5.1 | `src/config/celery.py` — Celery app + 4 queues (high, low, extraction, dlq). | F-3.1 |
| 5.2 | `src/celery_app/tasks/colorization.py` — page-level colorization task. | F-3.1 |
| 5.3 | `src/celery_app/tasks/lookahead.py` — enqueue ch N+1 → N+5. | F-3.4 |
| 5.4 | `src/services/lookahead_engine.py` — trigger logic. | F-3.4 |
| 5.5 | Priority routing middleware. | F-3.6 |
| 5.6 | DLQ persistence: on max retries, write to `celery_jobs.status='failed'`. | F-3.5 |
| 5.7 | `src/services/cache_manager.py` — Redis SETEX with key patterns. | F-4.1 |
| 5.8 | Concurrency limits per queue (e.g., high=4, low=2). | F-3.1 |
| 5.9 | Tests: enqueue, priority, DLQ behavior. | — |

**Exit criteria:** Open chapter → colorized page arrives in 3–15 s; next chapter auto-enqueued; failed jobs persisted.

---

## Phase 6 — Caching, Delivery, & Observability

**Goal:** Production-grade caching layer + full observability.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 6.1 | `src/services/cache_manager.py` — get/set/invalidate, TTL-aware. | F-4.1 |
| 6.2 | B&W proxy cache layer (S3 + CloudFront). | F-4.2 |
| 6.3 | `src/websocket/connection_manager.py` — WS connection registry. | F-4.3 |
| 6.4 | `src/routers/websocket.py` — `/ws/reader/{user_id}`. | F-4.3 |
| 6.5 | `page_colorized` event schema + JSON contract. | F-4.3 |
| 6.6 | Prometheus instrumentation: histograms, counters, gauges. | F-4.4 |
| 6.7 | `infra/monitoring/prometheus.yml` scrape config. | F-4.4 |
| 6.8 | Grafana dashboards: GPU, queue, cache, latency. | F-4.5 |
| 6.9 | OpenTelemetry tracing (opt-in). | F-4.7 |
| 6.10 | Distributed log correlation across services. | F-4.6 |
| 6.11 | Rate limiting middleware (`slowapi`). | F-4.9 |
| 6.12 | API key + JWT auth on all routes. | F-4.9 |
| 6.13 | Circuit breakers on MangaDex + Consumet. | F-4.8 |
| 6.14 | Admin router: `/admin/reindex/{manga_id}`, `/admin/cache/purge`. | — |
| 6.15 | End-to-end latency test: 10-page chapter in < 30 s. | — |
| 6.16 | Load test: 50 concurrent chapter opens. | — |
| 6.17 | Documentation: OpenAPI export, runbook. | — |

**Exit criteria:** 50 concurrent users; 99% requests succeed; dashboards show all metrics; no leaked GPU memory.

---

## Phase 7 — Frontend Foundation

**Goal:** Next.js app boots, design system in place, catalog browseable.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 7.1 | Next.js App Router scaffold, TS strict. | F-5.1 |
| 7.2 | Tailwind config + design tokens. | design.md |
| 7.3 | UI primitives: `Button`, `Card`, `Input`, `Spinner`, `Badge`, `Modal`. | — |
| 7.4 | Layout: `Header`, `Footer`, theme toggle. | — |
| 7.5 | Zustand stores: `useUIStore`, `useReaderStore`. | — |
| 7.6 | TanStack Query setup with default fetcher. | — |
| 7.7 | `src/lib/api.ts` — typed fetch wrapper mirroring backend schemas. | — |
| 7.8 | `src/lib/websocket.ts` — reconnecting WS client. | F-5.3 |
| 7.9 | Landing page (`/`). | — |
| 7.10 | Catalog page (`/catalog`) — list of anime. | F-5.6 |
| 7.11 | Manga detail page (`/manga/[id]`). | F-5.6 |
| 7.12 | MangaCard component. | — |
| 7.13 | Search bar (debounced). | F-5.6 |
| 7.14 | Skeleton loaders + lazy image. | F-5.4 |
| 7.15 | Dark/light theme with `next-themes`. | design.md |
| 7.16 | Vitest setup + 1 component test. | — |
| 7.17 | Playwright setup. | — |

**Exit criteria:** Browse catalog, click into manga, see metadata, theme toggle works.

---

## Phase 8 — Reader UX & Colorization Integration

**Goal:** The core product experience works end-to-end.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 8.1 | `src/app/read/[id]/[chapter]/page.tsx` — reader page. | F-5.1 |
| 8.2 | `PageView` component — B&W image + WebSocket-driven color swap. | F-5.2, F-5.3 |
| 8.3 | `SkeletonPage` — B&W placeholder + "Colorizing…" badge. | F-5.2 |
| 8.4 | `useWebSocket` hook — connect, reconnect, dispatch. | F-5.3 |
| 8.5 | `useColorizedPage` hook — fetch + WS subscribe. | F-5.3 |
| 8.6 | Smooth CSS transition on color swap (no flash). | F-5.3 |
| 8.7 | `LookaheadIndicator` — subtle hint when next chapter is ready. | F-5.5 |
| 8.8 | `useReadingProgress` hook — save + restore. | F-5.7 |
| 8.9 | Pagination (next/prev chapter). | — |
| 8.10 | Bookmarks / library page. | F-5.8 |
| 8.11 | Error boundary at route level. | — |
| 8.12 | Mobile responsiveness (touch gestures, viewport). | F-5.1 |
| 8.13 | Keyboard shortcuts (arrow keys, space). | — |
| 8.14 | Offline fallback (cached pages). | F-4.1 |
| 8.15 | E2E test: open chapter → see B&W → see color within 10 s. | — |
| 8.16 | Lighthouse: Performance ≥ 90, Accessibility ≥ 95. | — |

**Exit criteria:** Open any chapter; B&W renders instantly; color arrives in < 15 s; chapter flip is instant when pre-cached.

---

## Phase 9 — Hardening, Polish, MVP Deployment

**Goal:** Production-ready MVP deployable to a single GPU server.

| Step | Deliverable | PRD Ref |
|---|---|---|
| 9.1 | Security review pass (deps, headers, CORS). | F-4.9 |
| 9.2 | Load test: 100 concurrent readers. | F-4.4 |
| 9.3 | GPU OOM stress test. | F-2.3 |
| 9.4 | Cache eviction tuning. | F-4.1 |
| 9.5 | Backup/restore runbook for PostgreSQL. | — |
| 9.6 | Disaster recovery: worker queue draining, manual cache purge. | — |
| 9.7 | API rate limit tuning per user tier. | F-4.9 |
| 9.8 | Documentation site (Docusaurus or Next.js MDX). | — |
| 9.9 | Demo seed script (`scripts/seed_db.py`) — 5 anime, 3 chapters each. | — |
| 9.10 | Public landing page. | — |
| 9.11 | Onboarding flow (sign-up, library). | F-5.8 |
| 9.12 | Analytics: PostHog or Plausible (privacy-friendly). | — |
| 9.13 | Sentry / error tracking. | — |
| 9.14 | Final accessibility audit (axe-core). | — |
| 9.15 | Deploy to staging EC2; smoke test. | — |
| 9.16 | Custom domain + SSL. | — |
| 9.17 | Portfolio write-up (blog post + GitHub README). | — |

**Exit criteria:** Stable public MVP at `https://neural-palette.dev` (or similar) with 5 anime demoable, 99% uptime over 7 days.

---

## Phase Dependencies

```
P0 → P1 → P2 → P3 → P4 → P5 → P6
                                   ↘
                                    P7 → P8
                                            ↘
                                             P9
```

- **P0** is mandatory first.
- **P1–P6** are strictly sequential (backend foundation → inference).
- **P7** can start as soon as P1 is done (frontend can mock data).
- **P8** requires P5 + P6 (needs backend endpoints + WS).
- **P9** requires all of P1–P8.

---

## Effort Estimates (Indicative)

| Phase | Backend | Frontend | Days (1 dev) |
|---|---|---|---|
| P0 — Setup | All | All | 1 |
| P1 — DB+Logging+Health | Backend | — | 2 |
| P2 — Ingestion | Backend | — | 2 |
| P3 — DNA Clustering | Backend | — | 3 |
| P4 — Inference | Backend | — | 4 |
| P5 — Queues+Lookahead | Backend | — | 2 |
| P6 — Caching+Obs | Backend | — | 3 |
| P7 — Frontend Foundation | — | Frontend | 2 |
| P8 — Reader UX | — | Frontend | 3 |
| P9 — Hardening+Deploy | All | All | 3 |
| **Total** | | | **~25 dev-days** |

---

*Update this file as phases complete. Each phase completion moves a ⬜ to ✅ in the memory tracker.*
