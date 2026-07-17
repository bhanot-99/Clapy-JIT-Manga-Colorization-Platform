# 🎨 JIT Manga Colorization Platform — System Architecture & Design Reference

> **Project Codename:** Neural Palette  
> **Tags:** `#machine-learning` `#system-design` `#computer-vision` `#streaming` `#portfolio-project` `#gen-ai`  
> **Status:** 🔬 Architecture & Research Phase  
> **Target:** Master's Application Portfolio / B2B SaaS Concept  
> **Last Updated:** July 2026

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem vs. Innovation](#2-problem-vs-innovation)
3. [Offline DNA Extraction Pipeline (Phase 1)](#3-offline-dna-extraction-pipeline-phase-1)
4. [Real-Time Inference Architecture (Phase 2)](#4-real-time-inference-architecture-phase-2)
5. [Full System Architecture Workflow](#5-full-system-architecture-workflow)
6. [Lookahead Background Streaming Engine](#6-lookahead-background-streaming-engine)
7. [Resource & Storage Economics](#7-resource--storage-economics)
8. [Technical Challenges & Mitigations](#8-technical-challenges--mitigations)
9. [Technology Stack](#9-technology-stack)
10. [Frontend Architecture](#10-frontend-architecture)
11. [Backend Architecture](#11-backend-architecture)
12. [Data Sourcing & Fetching APIs](#12-data-sourcing--fetching-apis)
13. [AI Algorithms & Model Details](#13-ai-algorithms--model-details)
14. [Implementation Roadmap](#14-implementation-roadmap)

---

## 1. Executive Summary

**Neural Palette** is a stateless, AI-driven middleware platform that dynamically colorizes black-and-white manga in real-time. Instead of hosting gigabytes of copyrighted, pre-colored images, the system acts as an intelligent rendering layer.

It pulls raw black-and-white pages from existing third-party APIs (like MangaDex), applies pre-extracted **"Visual DNA"** — color palettes, tone curves, and style vectors derived from the anime adaptation — and streams the colorized output to users via progressive lookahead streaming.

### Core Innovation

> **Transforming a heavy $O(N)$ storage problem into a lightweight $O(1)$ compute pipeline.**

```
TRADITIONAL APPROACH          NEURAL PALETTE APPROACH
─────────────────────         ───────────────────────
Store 1.2 GB per manga   →    Store ~10 MB style vector
Pay for CDN at rest      →    Pay only during reads
Legal liability (DMCA)   →    Act as a renderer/router
Manual hours per series  →    2-hour automated extraction
```

---

## 2. Problem vs. Innovation

### 2.1 The Traditional Approach (Flawed)

Historically, fan communities or publishers manually colorize manga or use AI to process entire libraries offline.

| Pain Point | Detail |
|---|---|
| **Storage Nightmare** | A 200-chapter manga fully colorized in high-res (WebP/JPEG) takes ~1.2 GB. Scaling to 10,000 series = **terabytes** of hot, expensive CDN storage. |
| **Legal Liability** | Hosting fully colored, ripped manga makes the platform a direct DMCA target from publishers like Shueisha or Viz Media. |
| **Operational Cost** | Colorizing entire libraries requires hundreds of manual hours or massive offline compute runs. |

### 2.2 The Neural Palette Approach (Elegant)

```
┌─────────────────────────────────────────────────────┐
│              NEURAL PALETTE PHILOSOPHY              │
│                                                     │
│   "Be a Calculator, Not a Hard Drive"               │
│                                                     │
│   ✓  Zero-State Architecture  →  0 hosted files     │
│   ✓  O(1) Data Footprint      →  ~10 MB per series  │
│   ✓  On-Demand Economics      →  Pay per read only  │
│   ✓  Auto-Scaling             →  Elastic GPU nodes  │
└─────────────────────────────────────────────────────┘
```

*Blue Lock's* entire visual identity reduces to a ~10 MB file containing color weights and LoRA (Low-Rank Adaptation) embeddings — not a single manga page hosted anywhere.

---

## 3. Offline DNA Extraction Pipeline (Phase 1)

Before a manga can be colorized on the fly, the system learns the anime's visual style. This is an **offline, one-time process per series**.

### 3.1 Pipeline Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                  PHASE 1 — OFFLINE DNA EXTRACTION                │
│                                                                  │
│   Anime Episodes (HLS Stream)                                    │
│          │                                                       │
│          ▼                                                       │
│   ┌─────────────┐     FFmpeg samples 1 FPS from HLS stream       │
│   │ Frame Sample│ ──────────────────────────────────────────►    │
│   └─────────────┘                                                │
│          │                                                       │
│          ▼                                                       │
│   ┌──────────────────┐   MiniBatchKMeans clusters dominant       │
│   │  K-Means Cluster │   palettes (protagonist, environment,     │
│   │  (OpenCV / SKL)  │   lighting moods) — incremental, 5 eps    │
│   └──────────────────┘   at a time to avoid OOM crashes          │
│          │                                                       │
│          ▼                                                       │
│   ┌──────────────────┐   Fine-tune SDXL with anime frames.       │
│   │  LoRA Fine-Tune  │   Output: ~50-100MB weight file encoding  │
│   │  (SDXL + Diffuse)│   art style, eye shapes, shading rules    │
│   └──────────────────┘                                           │
│          │                                                       │
│          ▼                                                       │
│   ┌──────────────────┐                                           │
│   │  Knowledge Graph │   JSON/Pickle metadata compiled:          │
│   │  Generation      │   {"character_1": "Isagi",                │
│   │                  │    "hair_color_hex": "#1a1f3b",           │
│   │                  │    "eye_color_hex": "#2e4b8f"}            │
│   └──────────────────┘                                           │
│          │                                                       │
│          ▼                                                       │
│   [ style_vector.json ] — ~1 MB. Stored in PostgreSQL.           │
└──────────────────────────────────────────────────────────────────┘
```

### 3.2 Step-by-Step Extraction

| Step | Process | Tool | Output |
|---|---|---|---|
| 1 | **Frame Sampling** | FFmpeg → Consumet HLS stream | Raw frames at 1 FPS, discarded after clustering |
| 2 | **Palette Clustering** | MiniBatchKMeans (Scikit-learn) | Dominant color clusters per character / mood |
| 3 | **LoRA Fine-Tuning** | SDXL + HuggingFace Diffusers | `style.safetensors` weight file (~50–100 MB) |
| 4 | **Knowledge Graph** | Custom Python compiler | `style_vector.json` (~1 MB) |

> **Rate Limit Workaround:** Using `MiniBatchKMeans`, the extractor can scrape and process 5 episodes per day via a cron job — avoiding anti-bot detection while incrementally building a comprehensive color profile.

---

## 4. Real-Time Inference Architecture (Phase 2)

When the user clicks "Read Chapter 1", the stateless engine takes over.

### 4.1 Per-Page AI Pipeline

```
   Raw B&W Manga Page (from MangaDex API)
                │
                ▼
   ┌─────────────────────────┐
   │   YOLOv8 Panel Splitter │   ◄── Trained on Manga109 dataset
   │  (Manga109 fine-tuned)  │      Slices page → individual panels
   └──────────┬──────────────┘
              │
              ▼
   ┌─────────────────────────┐
   │  OCR Text-Bubble Masker │  ◄── comic-text-detector
   │                         │      Masks dialogue to protect readability
   └──────────┬──────────────┘
              │
              ▼
   ┌─────────────────────────┐
   │  FFT Screentone Filter  │  ◄── Gaussian blur / FFT pre-process
   │                         │      Removes Moire artifacts from dot shading
   └──────────┬──────────────┘
              │
              ▼
   ┌──────────────────────────────────────────┐
   │       ControlNet + LoRA Inference        │
   │                                          │
   │  ControlNet (Lineart) ──────────┐        │
   │  "Tracing paper" locks ink      │        │
   │  lines — AI paints inside only  │        │
   │                                 ▼        │
   │  LoRA Style Vector ──► Conditioned SDXL  │
   │  (from style_vector.json)                │
   │                                          │
   │  IP-Adapter ref from Panel N-1 ──────────┤
   │  (Cross-frame temporal consistency)      │
   └──────────────────────────────────────────┘
              │
              ▼
   Colorized Panel (WebP) → Redis Cache → WebSocket Push
```

### 4.2 Temporal Consistency via Reference-Guided Colorization

Using **MangaNinja (CVPR 2025)** — a dual-UNet architecture with reference attention:

```
  Panel N-1 (colorized) ──┐
                           ├──► Patch Shuffle Module ──► Color Map to Panel N
  Panel N   (B&W)    ─────┘
                                      │
                                      ▼
                          Temporally Consistent Output
                          (Isagi's jersey stays #1a1f3b across all panels)
```

---

## 5. Full System Architecture Workflow

```mermaid
graph TD
    %% User Action
    User[👤 User: Requests Chapter 5] --> API_Layer[FastAPI Backend / WebSocket]

    %% API Routing
    API_Layer --> CacheCheck{Is Ch.5 in Redis?}

    %% Cache Hit Path
    CacheCheck -->|✅ Cache Hit| Stream[⚡ Stream WebP to Reader UI]

    %% Cache Miss Path
    CacheCheck -->|❌ Cache Miss| FetchManga[Fetch B&W Array from MangaDex API]
    FetchManga --> ProxyCache{B&W Proxy Cache\nCloudflare / S3}
    ProxyCache -->|Cached 30d| GPU_Queue
    ProxyCache -->|Not cached| ExternalAPI[MangaDex External API]
    ExternalAPI --> ProxyCache

    %% GPU Processing
    GPU_Queue[Push to Celery Task Queue] --> GPUWorker[🖥️ GPU Worker Nodes]
    GPUWorker --> LoadDNA[Load 1MB Anime Style Vector]
    LoadDNA --> Diffuser[ControlNet + LoRA Inference]
    Diffuser --> SaveCache[💾 Save Output to Redis TTL Cache]

    %% Output
    SaveCache --> Stream

    %% Lookahead Magic
    Stream --> TriggerLookahead((🔮 Trigger Lookahead Engine))
    TriggerLookahead -.->|User reads Ch 5, background queue fires| GPU_Queue_LowPriority[Low Priority Queue:\nColorize Ch 6–10 in Background]
    GPU_Queue_LowPriority -.-> GPUWorker
```

---

## 6. Lookahead Background Streaming Engine

The **Human-Paced Buffer** is the key UX innovation. AI inference takes 3–15 seconds per page — but users take 3–5 minutes to read a chapter. We exploit this gap entirely.

### 6.1 Streaming Flow

```
TIME ──────────────────────────────────────────────────────────────►

T=0s    User opens Chapter 5
        └── Browser instantly receives raw B&W pages (MangaDex)
        └── WebSocket connection opens: "Colorizing in background..."
        └── HIGH PRIORITY: Chapter 5, Page 1 pushed to GPU queue

T=3s    GPU finishes Page 1 colorized WebP
        └── WebSocket event fires
        └── Browser DOM: B&W image REPLACED with colorized image (no refresh)

T=10s   User finishes reading Page 1 (avg 10s)
        └── Pages 2–10 of Ch. 5 already queued on GPU

T=3min  User finishes Chapter 5
        └── Chapter 6 is ALREADY fully colorized in Redis
        └── "Next Chapter" click = INSTANT (zero wait)

T=5min  Chapter 7–10 finish in LOW PRIORITY background queue

T+7d    If no user requests Ch. 6 content → Redis TTL auto-deletes
        └── Frees cache memory at zero manual cost
```

### 6.2 WebSocket Event Schema

```json
{
  "event": "page_colorized",
  "chapter": 5,
  "page": 1,
  "image_url": "data:image/webp;base64,...",
  "ttl_remaining_hours": 168,
  "next_page_eta_ms": 3200
}
```

---

## 7. Resource & Storage Economics

### 7.1 Cost Comparison Table

| Metric | Traditional (File Hosting) | Neural Palette (Middleware) | Reduction |
|---|---|---|---|
| **Storage per series** | 1.2 GB – 5 GB+ | ~1 MB – 100 MB | **99%+** |
| **CDN hot storage cost** | High (always-on) | Near zero | **~$0 at rest** |
| **Legal hosting liability** | High (DMCA risk) | Low (API router) | ✅ Safe for portfolio |
| **Scalability ceiling** | Hard drive space | Concurrent GPU slots | Elastic with EC2 |
| **New series setup time** | Hundreds of manual hours | ~2 hours (automated) | **~50x faster** |
| **Cost when not in use** | Ongoing CDN fees | $0 (ephemeral TTL) | **100% savings** |

### 7.2 Storage Footprint Visualization

```
TRADITIONAL (10,000 series):                    NEURAL PALETTE (10,000 series):
┌──────────────────────────┐                    ┌───────┐
│                          │                    │       │
│                          │                    │ 100GB │  ← style vectors only
│      ~12–50 TB           │                    │       │
│    colored image CDN     │        vs          └───────┘
│                          │
│                          │
│                          │
└──────────────────────────┘
```

---

## 8. Technical Challenges & Mitigations

### Challenge 1 — Temporal Consistency ("The Flickering Problem")

**Problem:** Each panel is generated in isolation. Isagi's jersey could be `#1a1f3b` in panel 1 and `#6a0dad` in panel 2 due to different shadow interpretations.

```
WITHOUT FIX:          Panel 1 ──► Panel 2 ──► Panel 3
                      [Dark Blue]  [Purple!]  [Navy?]   ← color drift

WITH IP-ADAPTER REF:  Panel 1 ──► Panel 2 ──► Panel 3
                      [Dark Blue] [Dark Blue] [Dark Blue] ← locked
                          └────────── reference ──────────┘
```

**Mitigation:** Cross-Frame Attention via **IP-Adapter**. Panel N-1's output is passed as a reference image when generating Panel N. Combined with **MangaNinja's patch shuffle module**, colors are precisely locked across all panels.

---

### Challenge 2 — Third-Party API Rate Limits

**Problem:** 100 simultaneous users reading *Blue Lock* = 100 MangaDex API hits per second → IP ban.

```
WITHOUT PROXY:
User A ──► MangaDex API ─► page data
User B ──► MangaDex API ─► page data   ← 100 hits/sec → IP BAN
User C ──► MangaDex API ─► page data

WITH B&W PROXY CACHE:
User A ──► Cloudflare/S3 Proxy ──► [miss] ──► MangaDex API (1 hit)
User B ──► Cloudflare/S3 Proxy ──► [hit] ──► cached B&W instantly
User C ──► Cloudflare/S3 Proxy ──► [hit] ──► cached B&W instantly
```

**Mitigation:** B&W proxy cache (Cloudflare / S3) with a 30-day TTL. MangaDex is hit **once per chapter**, ever. Extraction cron jobs are rate-limited to 5 episodes/day.

---

### Challenge 3 — Screentone Moire Artifacts

**Problem:** Manga uses dot-pattern "screentones" for shading. Diffusion models interpret dots as high-frequency noise → pixelated, ugly output.

```
RAW INPUT:           AI WITHOUT FILTER:      AI WITH FFT FILTER:
[■ ■ ■ ■ ■ ■]  →    [ugly pixel blobs]  →   [clean flat gradient]
[■   ■   ■  ]
[■ ■ ■ ■ ■ ■]       ❌ Moire pattern        ✅ Clean grayscale base
```

**Mitigation:** FFT / Gaussian blur pre-processing step that converts dot grids into smooth flat-gray gradients before the image reaches ControlNet.

---

### Challenge 4 — Out-of-Distribution New Characters

**Problem:** Character introduced in Chapter 50, but offline extraction only covered Episodes 1–10. The style vector doesn't know their colors.

**Mitigation:** MangaNinja's reference-guided approach. The backend detects the new chapter, queries the API for the **colored chapter cover**, and extracts the new character's palette on-the-fly — no pre-trained offline vector required.

```
New Character Detected
        │
        ▼
Fetch Colored Chapter Cover (from API)
        │
        ▼
MangaNinja extracts palette via patch correspondence
        │
        ▼
Colorize immediately — no retraining needed
```

---

### Challenge 5 — Cold Start Inference Latency

**Problem:** Diffusion inference = 3–15 seconds per page. Users cannot wait that long per page turn.

**Mitigation:** The lookahead buffer (Section 6). The B&W page is served **instantly**; the colorized version **replaces it** via WebSocket when ready. By the time the user turns the page, the next page is already done.

---

### Summary: Challenges vs. Solutions

| # | Challenge | Impact | Solution | Complexity |
|---|---|---|---|---|
| 1 | Color flickering between panels | High — breaks immersion | IP-Adapter + MangaNinja reference attention | Medium |
| 2 | API rate limiting | High — service disruption | B&W proxy cache + cron rate limiting | Low |
| 3 | Screentone Moire artifacts | Medium — degrades quality | FFT / Gaussian blur pre-processing | Low |
| 4 | New/unknown characters | Medium — wrong colors | Reference-guided colorization from chapter cover | Medium |
| 5 | Cold start latency | High — ruins UX | Human-paced lookahead buffer + WebSocket push | High |

---

## 9. Technology Stack

### 9.1 Full Stack Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                         FRONTEND LAYER                           │
│   React.js / Next.js  ·  Tailwind CSS  ·  WebSocket Client       │
│   Lazy Loading  ·  Skeleton UX  ·  Image DOM Replacement         │
└─────────────────────────────┬────────────────────────────────────┘
                              │ HTTP / WebSocket
┌─────────────────────────────▼────────────────────────────────────┐
│                          API LAYER                               │
│   FastAPI (Python)  ·  Async Endpoints  ·  WebSocket Server      │
│   Stateless Routing  ·  MangaDex Proxy  ·  Cache Logic           │
└──────────┬──────────────────────────────────────────┬────────────┘
           │ Task Queue                                │ DB Reads
┌──────────▼──────────────┐              ┌────────────▼────────────┐
│      TASK LAYER         │              │       DATA LAYER        │
│  Celery + RabbitMQ      │              │   Redis (hot cache TTL) │
│  High / Low Priority    │              │   PostgreSQL (metadata) │
│  GPU Worker Nodes       │              │   S3 / Cloudflare (B&W) │
└──────────┬──────────────┘              └─────────────────────────┘
           │ GPU Inference
┌──────────▼─────────────────────────────────────────────────────────┐
│                         ML / AI LAYER                              │
│   PyTorch · HuggingFace Diffusers · SDXL + ControlNet (Lineart)    │
│   YOLOv8 (Manga109)  ·  IP-Adapter  ·  MangaNinja (CVPR 2025)      │
│   OpenCV  ·  comic-text-detector  ·  Scikit-learn (MiniBatchKMeans │
└────────────────────────────────────────────────────────────────────┘
```

### 9.2 Library Reference

| Category | Library / Tool | Purpose |
|---|---|---|
| **Diffusion** | `diffusers` (HuggingFace) | SDXL + ControlNet pipeline |
| **Deep Learning** | `PyTorch` | Model training and inference |
| **Object Detection** | `YOLOv8` (Ultralytics) | Manga panel segmentation |
| **Image Processing** | `OpenCV` | FFT filter, frame extraction |
| **OCR / Text Mask** | `comic-text-detector` | Speech bubble masking |
| **Clustering** | `scikit-learn` MiniBatchKMeans | Incremental palette extraction |
| **API Framework** | `FastAPI` | Async REST + WebSocket server |
| **Task Queue** | `Celery` + `RabbitMQ` | GPU job scheduling |
| **Hot Cache** | `Redis` | Colorized page TTL caching |
| **Persistence** | `PostgreSQL` | Style vectors, user progress |
| **Frontend** | `React.js` / `Next.js` | Comic reader UI |
| **Styling** | `Tailwind CSS` | Rapid UI development |
| **Video Processing** | `FFmpeg` | Frame sampling from HLS |
| **Data Source** | `MangaDex API` | Raw B&W manga pages |
| **Streaming Source** | `Consumet API` | Anime HLS streaming links |

---

## 10. Frontend Architecture

The frontend must be **ultra-lightweight**, prioritizing the illusion of instantaneous loading. All heavy compute happens server-side.

### 10.1 Reader UX State Machine

```
                    User Opens Chapter
                           │
                           ▼
              ┌────────────────────────┐
              │  SKELETON STATE        │
              │  B&W pages load from   │
              │  MangaDex instantly    │
              │  "Colorizing..." badge │
              └────────────┬───────────┘
                           │
              WebSocket event received (page_colorized)
                           │
                           ▼
              ┌────────────────────────┐
              │  COLORIZED STATE       │
              │  DOM img src replaced  │
              │  No page reload needed │
              │  Smooth CSS transition │
              └────────────┬───────────┘
                           │
                  User scrolls to next page
                           │
                           ▼
              ┌────────────────────────┐
              │  LOOKAHEAD STATE       │
              │  Next chapter already  │
              │  in Redis buffer       │
              │  "Next Chapter" = fast │
              └────────────────────────┘
```

### 10.2 Key Frontend Requirements

| Requirement | Implementation |
|---|---|
| **Device Agnostic** | Mobile, tablet, desktop — no local GPU needed |
| **Lazy Loading** | Images rendered sequentially as user scrolls |
| **Zero Flash** | B&W → color swap is seamless (CSS transition) |
| **WebSocket** | Persistent connection; DOM updated on push |
| **Skeleton UX** | B&W pages as placeholder until color arrives |

---

## 11. Backend Architecture

### 11.1 Request Lifecycle

```
User Request: "Blue Lock, Chapter 5"
        │
        ▼
  FastAPI Router
        │
        ├──► Redis lookup: "bluelock:ch5:colorized" ?
        │         │
        │    HIT  └──► Stream WebP directly ──► done
        │
        └──► MISS
              │
              ▼
        Cloudflare S3 B&W Proxy
              │
              ├──► Cache HIT: fetch cached B&W bytes
              │
              └──► Cache MISS: call MangaDex API → cache 30d
                         │
                         ▼
              Push to Celery HIGH PRIORITY queue
                         │
                         ▼
              GPU Worker picks up job
                         │
                         ├── Load style_vector.json from PostgreSQL
                         ├── Run AI pipeline (YOLOv8 → ControlNet → LoRA)
                         └── Save WebP to Redis (TTL = 7 days)
                                    │
                                    ▼
              WebSocket server pushes colorized page to browser
```

### 11.2 Queue Priority System

| Queue | Priority | Contents | GPU Allocation |
|---|---|---|---|
| `HIGH` | Immediate | Current chapter, pages being actively read | 70% |
| `LOW` | Background | Lookahead chapters (N+1 to N+5) | 30% |
| `EXTRACTION` | Scheduled | Anime DNA extraction cron jobs | Off-peak only |

---

## 12. Data Sourcing & Fetching APIs

### 12.1 External API Dependency Map

```
┌─────────────────────────────────────────────────────┐
│                  NEURAL PALETTE BACKEND             │
│                                                     │
│  ┌──────────────┐      ┌────────────────────────┐   │
│  │ MangaDex API │◄─────│  B&W Page Proxy Cache  │   │
│  │ (B&W Pages)  │      │  (Cloudflare / S3, 30d)│   │
│  └──────────────┘      └────────────────────────┘   │
│                                                     │
│  ┌──────────────┐      ┌────────────────────────┐   │
│  │ Consumet API │◄─────│  FFmpeg HLS Sampler    │   │
│  │ (Anime HLS)  │      │  (1 FPS, discarded)    │   │
│  └──────────────┘      └────────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

| API | Data Provided | Usage Pattern | Rate Limit Strategy |
|---|---|---|---|
| **MangaDex** | Raw B&W manga page arrays | On user request (cache-miss only) | 30-day S3 proxy cache |
| **Consumet** | Anime HLS `.m3u8` streaming links | Offline extraction only | 5 episodes/day cron, no bulk download |

---

## 13. AI Algorithms & Model Details

### 13.1 Model Architecture Summary

| Model | Role | Training Data | Output |
|---|---|---|---|
| **SDXL + ControlNet** | Core colorization engine | Anime frames + LoRA fine-tune | Colorized WebP panels |
| **YOLOv8** | Panel detection & segmentation | Manga109 dataset | Panel bounding boxes |
| **IP-Adapter** | Temporal color reference injection | Panel N-1 as reference | Color-consistent Panel N |
| **MangaNinja** | Reference-guided colorization (CVPR 2025) | Dual-UNet + patch shuffle | Precise cross-panel color mapping |
| **MiniBatchKMeans** | Anime color palette extraction | 5-episode batches | Cluster centroids → JSON |
| **comic-text-detector** | Speech bubble masking | Manga OCR training data | Binary mask over text regions |

### 13.2 ControlNet Colorization — Conceptual Flow

```
ControlNet = "Tracing Paper"

Input B&W Page:          ControlNet Guide:         Final Output:
┌──────────────┐         ┌──────────────┐          ┌──────────────┐
│  ████  █     │         │  ████  █     │          │  ▓▓▓▓  ▒     │
│  █  █  ██    │  +  →   │  █  █  ██    │    =     │  █  █  ▒▒    │
│  ████  █  █  │  LoRA   │  ████  █  █  │          │  ▓▓▓▓  █  ▓  │
└──────────────┘         └──────────────┘          └──────────────┘
   Ink lines               Lines LOCKED              Colors APPLIED
   preserved               by ControlNet             by LoRA style
```

---

## 14. Implementation Roadmap

### 14.1 8-Week Sprint Plan

```
WEEK 1–2   ████████░░░░░░░░   PROOF OF CONCEPT
           └── Local Jupyter notebook pipeline
           └── 1 manga page + 1 palette → 1 colored output via ControlNet
           └── Goal: validate the core inference loop works

WEEK 3–4   ░░░░████████░░░░   DNA EXTRACTION SCRIPT
           └── Write offline Python extractor
           └── Download anime episode → FFmpeg frame sample → K-Means cluster
           └── Save style_vector.json output
           └── Goal: fully automated 1MB style file per anime

WEEK 5–6   ░░░░░░░░████████   THE ENGINE
           └── Build FastAPI + Celery background queue
           └── Implement lookahead buffering logic
           └── Test WebSocket push locally with mock GPU jobs
           └── Goal: end-to-end colorization request lifecycle

WEEK 7–8   ████████████████   THE PRODUCT
           └── Build React comic reader frontend
           └── Connect to MangaDex API (live pages)
           └── Deploy MVP on AWS EC2 + Redis
           └── Goal: publicly demonstrable portfolio project
```

### 14.2 Milestone Checklist

| Week | Milestone | Deliverable | Status |
|---|---|---|---|
| 1–2 | PoC notebook | Colored manga page output | ⬜ Pending |
| 3–4 | Extraction script | `style_vector.json` for 1 anime | ⬜ Pending |
| 5–6 | Backend engine | FastAPI + Celery + WebSocket working | ⬜ Pending |
| 7–8 | MVP deployment | Live demo URL | ⬜ Pending |

---

## Appendix: Key Acronyms & Terms

| Term | Definition |
|---|---|
| **LoRA** | Low-Rank Adaptation — lightweight fine-tuning method for diffusion models |
| **ControlNet** | Conditioning mechanism that locks spatial structure (ink lines) during generation |
| **SDXL** | Stable Diffusion XL — base diffusion model used for colorization |
| **YOLOv8** | Real-time object detection model for manga panel segmentation |
| **IP-Adapter** | Image Prompt Adapter — injects a reference image's style into generation |
| **MangaNinja** | CVPR 2025 dual-UNet model for reference-guided manga colorization |
| **JIT** | Just-In-Time — compute happens on demand, not pre-processed |
| **TTL** | Time-To-Live — Redis expiry timer for ephemeral cache entries |
| **HLS** | HTTP Live Streaming — the `.m3u8` format used by Consumet API |
| **DNA Extraction** | The offline process of distilling an anime's visual style into a 1 MB file |

---

*Architecture authored as part of Master's Application Portfolio — 2026*
