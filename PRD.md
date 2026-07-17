# Product Requirements Document — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.0 — Foundation
> **Last Updated:** July 2026
> **Owner:** Lead Architect / AI Engineering Team

---

## 1. Product Vision

Neural Palette is a **stateless, AI-driven middleware platform** that dynamically colorizes black-and-white manga in real time. Instead of hosting gigabytes of pre-colored images (the traditional, storage-heavy approach), it acts as an intelligent rendering layer that:

1. Pulls raw B&W pages from third-party APIs (MangaDex).
2. Applies pre-extracted "Visual DNA" — color palettes, tone curves, and LoRA style vectors derived from the anime adaptation.
3. Streams colorized output to users via progressive lookahead, masking the inherent diffusion-model latency.

### 1.1 Core Innovation

> **Transform a heavy O(N) storage problem into a lightweight O(1) compute pipeline.**

| Traditional | Neural Palette |
|---|---|
| Store 1.2 GB per manga | Store ~10 MB style vector |
| Pay for CDN at rest | Pay only during reads |
| Legal liability (DMCA) | Renderer/router — minimal liability |
| Manual hours per series | 2-hour automated extraction |

### 1.2 Mantra

> **"Be a Calculator, Not a Hard Drive."**

---

## 2. Target Users

### 2.1 Primary Personas

| Persona | Description | Core Need | Tech Comfort |
|---|---|---|---|
| **Manga Enthusiast (Casual Reader)** | Reads 3–5 chapters/week on phone/tablet. Wants color without paying for premium tiers. | Instant, beautiful colorization with no learning curve. | High — expects modern SPA UX. |
| **Power Reader / Binger** | Reads 20+ chapters/session; explores new series aggressively. | Zero perceived wait between chapters. | High. |
| **Anime Crossover Fan** | Has seen the anime; wants to read the manga with the same visual feel. | Colors must match the anime's palette faithfully. | Medium–High. |
| **API / B2B Integrator** *(future)* | Other reader-app developers who want colorization as a service. | Stable, documented, rate-limited REST + WebSocket API. | High (developer). |

### 2.2 Out-of-Scope Personas (v1)

- **Professional colorists** (we are not a manual editing tool).
- **Publishers / rights-holders** (we are a renderer, not a host).
- **Mobile app users** (v1 is a responsive web app; native apps are post-MVP).

### 2.3 User Stories (Representative)

- *As a casual reader, I want to open a chapter and see colors appear seamlessly while I read, not after a long wait.*
- *As a power reader, I want the next chapter to be ready the moment I finish the current one.*
- *As an anime fan, I want Isagi's jersey to stay `#1a1f3b` across every panel of every chapter.*
- *As a developer, I want a documented REST + WebSocket API I can integrate with.*

---

## 3. Functional Feature List

### 3.1 Phase 1 — Foundation & DNA Extraction (Backend, Offline)

| ID | Feature | Description |
|---|---|---|
| F-1.1 | Anime Metadata Catalog | CRUD over anime series (title, episode count, source API, external IDs, cover, synopsis). |
| F-1.2 | DNA Storage | Persist `color_palette_json` (RGB centroids, hex codes, cluster sizes, dominance rank) + optional LoRA path. |
| F-1.3 | Reading Status Tracking | Per-user `user_id × manga_id` progress (chapter, page, last-read timestamp, device, lookahead hint). |
| F-1.4 | Celery Job Registry | Persistent job records with status, retries, priority, error reasons (enables DLQ). |
| F-1.5 | Audit & Error Logs | Structured event logs (`api_request`, `dna_extraction`, `inference_complete`, `cache_hit`, `error`, `gpu_alert`). |
| F-1.6 | HLS Frame Extractor (Local & API) | Strategy pattern: `LocalFileStrategy` (OpenCV) + `APIStreamStrategy` (FFmpeg bridge). Batched yields (100 frames/batch). |
| F-1.7 | Frame Preprocessing | BGR→RGB, 512×512 resize (INTER_AREA), float32 normalize. |
| F-1.8 | MiniBatchKMeans Clustering | Incremental clustering (8 default clusters, `n_init=10`, random_state=42). Memory-guarded (auto-reduces clusters at 8 GB). |
| F-1.9 | Centroid Validation & JSON Serialization | Bounds/NaN checks; Pydantic `DNAMetadata` schema. |
| F-1.10 | Optional LoRA Trainer | SDXL + PEFT fine-tune, `.safetensors` output, GPU-memory guard. |
| F-1.11 | DNA Persistence + S3 Backup | Save to PostgreSQL; mirror LoRA files to S3. |
| F-1.12 | Scheduled Extraction Cron | Daily schedule of 5 pending anime extractions via Celery Beat. |
| F-1.13 | Retry / Backoff Utility | Exponential backoff with jitter for all external API calls. |
| F-1.14 | Health Probes | `/health/live`, `/health/ready` (DB + Redis + GPU), `/health/full`. |

### 3.2 Phase 2 — Core JIT Inference Engine (Backend, Real-time)

| ID | Feature | Description |
|---|---|---|
| F-2.1 | Inference Pipeline State Machine | `INITIALIZED → PANEL_SEGMENTATION → TEXT_PROTECTION → SCREENTONE_FILTERING → CONDITIONING → INFERENCE → POST_PROCESSING → COMPLETED`. |
| F-2.2 | Model Loader with CPU Fallback | Loads SDXL, ControlNet (lineart), YOLOv8. Falls back to `float32` on CPU if GPU unavailable/OOM. |
| F-2.3 | GPU Memory Monitor | Prometheus gauges, warning (85%) + critical (95%) thresholds, manual `empty_cache()`. |
| F-2.4 | YOLOv8 Panel Segmenter | Manga109 fine-tuned detector; bounding boxes + confidences; fallback returns whole image. |
| F-2.5 | OCR Text-Bubble Masker | Tesseract-based; creates binary mask; white overlay preserves text. |
| F-2.6 | FFT Screentone Defogger | High-pass FFT + Gaussian blur to remove Moire dot patterns. |
| F-2.7 | Conditioning Token Merger | Lineart (ControlNet) + LoRA style vector + IP-Adapter reference from previous panel. |
| F-2.8 | Diffusion Inference (deterministic) | `manual_seed(md5(anime:ch:page:panel))` for reproducible output. OOM → retry with `num_inference_steps=15`. |
| F-2.9 | Page Reassembly + Unsharp Mask | Composite panels back to full page; apply unsharp mask for clarity. |
| F-2.10 | WebP Encoder | Quality 85, method 6, targets 200–400 KB/page. |
| F-2.11 | Partial Failure Recovery | Max 3 retries; on final failure, fall back to original B&W panel (graceful degradation). |

### 3.3 Phase 3 — Task Queue, Priority Routing, & Lookahead (Backend)

| ID | Feature | Description |
|---|---|---|
| F-3.1 | High-Priority Queue | Current chapter, currently-reading pages (70% GPU allocation). |
| F-3.2 | Low-Priority Lookahead Queue | Chapters N+1 to N+5 (30% GPU allocation). |
| F-3.3 | Extraction Queue (Off-peak) | DNA extraction cron jobs, scheduled during low-traffic windows. |
| F-3.4 | Lookahead Trigger Engine | On chapter open, auto-enqueue next 1–5 chapters at low priority. |
| F-3.5 | Dead Letter Queue | Tasks exceeding `max_retries` are persisted to `celery_jobs` with `status='failed'` and `failed_reason`. |
| F-3.6 | Priority Routing Middleware | Examines reading-progress hint to pick queue. |

### 3.4 Phase 4 — Caching, Delivery, & Observability (Backend + Infra)

| ID | Feature | Description |
|---|---|---|
| F-4.1 | Redis Color Cache | Key pattern `{anime}:ch{n}:p{m}:colorized`; 7-day TTL. |
| F-4.2 | B&W Proxy Cache (Cloudflare/S3) | 30-day TTL on raw B&W pages; protects MangaDex from rate-limit bans. |
| F-4.3 | WebSocket Push Server | `page_colorized` event with `image_url` (base64 or CDN), `ttl_remaining_hours`, `next_page_eta_ms`. |
| F-4.4 | Prometheus Metrics | `gpu_memory_used_bytes`, `inference_duration_seconds`, cache hit/miss counters, queue depth. |
| F-4.5 | Grafana Dashboards | Pre-built: GPU health, queue depth, cache hit ratio, p50/p95/p99 inference latency. |
| F-4.6 | Structured JSON Logging | `structlog` + `python-json-logger`; correlation IDs across services. |
| F-4.7 | Distributed Tracing (optional) | OpenTelemetry support gated by `ENABLE_DISTRIBUTED_TRACING`. |
| F-4.8 | Circuit Breakers | For MangaDex + Consumet APIs (3 failures in 60s → open for 5 min). |
| F-4.9 | API Key + JWT Auth | All endpoints behind auth; per-key rate limits. |

### 3.5 Phase 5 — Frontend (React/Next.js Reader)

| ID | Feature | Description |
|---|---|---|
| F-5.1 | Responsive Reader | Mobile, tablet, desktop; no local GPU required. |
| F-5.2 | Skeleton UX (B&W Placeholder) | B&W pages render instantly from MangaDex; "Colorizing…" badge. |
| F-5.3 | WebSocket DOM Replacement | `page_colorized` event swaps `<img src>` with colorized WebP; smooth CSS transition (no flash). |
| F-5.4 | Lazy Loading | Sequential image render as user scrolls. |
| F-5.5 | Lookahead Indicator | Subtle UI hint when next chapter is pre-colorized ("Ready ⚡"). |
| F-5.6 | Manga Browser | Search/browse anime catalog; cover art, synopsis, episode list. |
| F-5.7 | Progress Tracking | Resume-from-last-page; persists per `user_id`. |
| F-5.8 | Library / Bookmarks | Save series; track reading status (read / reading / plan-to-read). |

---

## 4. Non-Functional Requirements

| Category | Requirement |
|---|---|
| **Performance** | First colorized page in < 5 s (after B&W loads); subsequent pages < 1 s perceived. |
| **Scalability** | Horizontal Celery worker scaling; stateless API allows 10× traffic without code change. |
| **Reliability** | 99.5% uptime target; partial failure recovery (B&W fallback) at 100% requirement. |
| **Security** | API key + JWT auth on all endpoints; secrets in env vars; S3 IAM roles. |
| **Observability** | Every request has a correlation ID; every Celery task logged with status, duration, error. |
| **Cost** | At rest, $0 CDN cost. Compute cost scales linearly with reads, not storage. |
| **Legal/Compliance** | Zero hosted copyrighted image content; only style vectors (mathematical abstraction). |
| **Portability** | Docker Compose for local dev; env-var driven config; cloud-agnostic. |

---

## 5. Success Metrics (KPIs)

| Metric | Target | Measurement |
|---|---|---|
| Time-to-first-color | < 5 s p95 | Prometheus histogram |
| Color cache hit rate | > 60% after 30 days | Redis INFO metrics |
| MangaDex API calls/day | < 100 (after warm cache) | Audit logs |
| GPU OOM incidents/day | 0 | Prometheus alerts |
| Inference p95 latency | < 12 s/page | Prometheus |
| User-perceived wait | < 1 s between colorized pages | Frontend telemetry |
| Series onboarded | 50 within 90 days | DB count |

---

## 6. Constraints & Assumptions

- **GPU availability**: 16 GB VRAM assumed for SDXL + LoRA; 8 GB minimum for inference.
- **MangaDex TOS**: B&W pages are fetched on cache-miss only; aggressive 30-day caching.
- **Consumet TOS**: 5-episode/day cron, never bulk download.
- **English-first**: UI strings in English; no i18n in v1.
- **Browser support**: Last 2 versions of Chrome, Firefox, Safari, Edge. No IE/legacy.

---

## 7. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| MangaDex rate-limits or bans us | Medium | High | 30-day S3 proxy cache; circuit breaker. |
| GPU OOM during peak | High | High | Memory monitor + auto CPU fallback + reduced-steps retry. |
| Color drift across panels (flickering) | High | High | IP-Adapter reference + MangaNinja patch shuffle. |
| Diffusion latency ruins UX | Certain | Critical | Lookahead buffer + WebSocket push (human-paced). |
| New character (out-of-distribution) | Medium | Medium | Reference-guided colorization from chapter cover. |
| Manga Screentone → Moire artifacts | High | Medium | FFT pre-process before ControlNet. |
| Loss of GPU worker | Low | High | Celery retries + DLQ; horizontal scaling. |

---

## 8. Out-of-Scope (v1)

- Native mobile apps.
- User-uploaded manga.
- Manual color correction tools.
- Multi-language UI.
- Payments / subscriptions.
- Publisher-licensed content (we remain a stateless renderer).
- Social features (comments, ratings).

---

## 9. Glossary

| Term | Definition |
|---|---|
| **JIT** | Just-In-Time — compute happens on demand, not pre-processed. |
| **Visual DNA** | A compact (~10 MB) style vector — color palettes + LoRA weights — distilled from an anime. |
| **LoRA** | Low-Rank Adaptation — lightweight fine-tuning for diffusion models. |
| **ControlNet** | Conditioning mechanism that locks spatial structure (ink lines). |
| **SDXL** | Stable Diffusion XL — base diffusion model. |
| **YOLOv8** | Real-time object detection; used for panel segmentation. |
| **IP-Adapter** | Image Prompt Adapter — injects reference image's style. |
| **MangaNinja** | CVPR 2025 dual-UNet model for reference-guided manga colorization. |
| **Lookahead** | Background pre-colorization of upcoming chapters while user reads. |
| **TTL** | Time-To-Live — Redis cache expiry. |
| **HLS** | HTTP Live Streaming (`.m3u8`) — Consumet's anime delivery format. |

---

*This PRD is a living document. Update as scope evolves.*
