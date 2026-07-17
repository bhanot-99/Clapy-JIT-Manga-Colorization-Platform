# Engineering Rules — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.0 — Foundation
> **Last Updated:** July 2026
> **Audience:** AI assistant (Claude) and human contributors

These rules are **non-negotiable**. They exist to keep the codebase clean, predictable, and reviewable across many sessions of AI-assisted development.

---

## 1. Non-Negotiable Engineering Rules

### 1.1 Code Style (Backend — Python)

| Rule | Specification |
|---|---|
| Python version | **3.10+** (use `from __future__ import annotations` everywhere). |
| Formatter | **Black** (line length 100). |
| Linter | **Ruff** (E, W, F, I, B, UP rules). |
| Type checker | **Mypy** (strict on `src/`, relaxed on `tests/`). |
| Imports | Sorted by Ruff (isort-compatible). |
| Naming | `snake_case` for functions/variables, `PascalCase` for classes, `UPPER_SNAKE` for constants. |
| Docstrings | **Google style**, mandatory for public modules, classes, functions. |
| Line length | 100 chars. |
| No bare `except:` | Always specify exception type. |
| No `print()` | Use `structlog.get_logger()`. |
| No `# noqa` without justification comment. |

### 1.2 Code Style (Frontend — TypeScript)

| Rule | Specification |
|---|---|
| TS version | **5.0+**, `"strict": true`. |
| Formatter | **Prettier** (single quote, semi, 100 cols). |
| Linter | **ESLint** (next/core-web-vitals, @typescript-eslint). |
| Naming | `camelCase` variables, `PascalCase` components, `UPPER_SNAKE` constants. |
| Components | Functional + hooks only. No class components. |
| State | Zustand for UI; TanStack Query for server. |
| No `any` | Use `unknown` + narrowing. |
| Props | Always type with `interface`, never `type` for component props. |
| Files | `PascalCase.tsx` for components, `camelCase.ts` for utils. |
| CSS | Tailwind utility classes only; no inline styles except for dynamic values. |

### 1.3 Git Workflow (when version control is initialized)

| Rule | Specification |
|---|---|
| Branching | `main` (stable), `feat/*`, `fix/*`, `chore/*`. |
| Commits | Conventional Commits: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`. |
| PRs | One feature per PR; description references PRD feature ID. |
| No force-pushes to `main`. | |
| No commits to `main` directly. | Always via PR. |

### 1.4 Testing

| Layer | Tool | Coverage Target |
|---|---|---|
| Backend unit | **pytest** | 80% on `src/services/`, 60% overall. |
| Backend integration | **pytest + httpx.AsyncClient** | All routers. |
| Frontend unit | **Vitest** + **React Testing Library** | All hooks + utilities. |
| Frontend e2e | **Playwright** | Critical paths: open chapter, see color. |
| ML | Snapshot tests on deterministic seeds. | |

**Rule:** No PR merges if test coverage drops below threshold.

### 1.5 Documentation

- Every public function has a Google-style docstring with `Args`, `Returns`, `Raises`.
- Every router endpoint has an OpenAPI summary + description.
- Every Celery task has a docstring explaining its inputs, side-effects, and failure modes.
- Architecture changes require an ADR (`/docs/adr/NNNN-title.md`).

---

## 2. Error Handling Standards

### 2.1 Backend Error Philosophy

> **Fail loud, fail safe, log everything, never silently swallow.**

### 2.2 The 5-Step Error Pattern

Every service-layer function MUST follow this pattern:

```python
async def risky_operation(x: int) -> Result:
    logger = structlog.get_logger()
    try:
        logger.info("operation_started", x=x)
        result = do_work(x)
        logger.info("operation_completed", x=x, result=result)
        return result
    except SpecificError as e:
        logger.error("operation_failed", x=x, error=str(e), error_type=type(e).__name__)
        raise ServiceError(f"risky_operation failed: {e}") from e
    except Exception as e:
        logger.critical("operation_unexpected_error", x=x, error=str(e), exc_info=True)
        raise
```

### 2.3 Exception Hierarchy

All custom exceptions live in `src/utils/exceptions.py`:

```python
class NeuralPaletteError(Exception): pass
class ConfigurationError(NeuralPaletteError): pass
class ExternalAPIError(NeuralPaletteError): pass        # MangaDex, Consumet
class RateLimitError(ExternalAPIError): pass
class CacheError(NeuralPaletteError): pass
class DatabaseError(NeuralPaletteError): pass
class GPUError(NeuralPaletteError): pass
class InferenceError(NeuralPaletteError): pass
class PanelDetectionError(InferenceError): pass
class TextDetectionError(InferenceError): pass
class DNAExtractionError(NeuralPaletteError): pass
class ValidationError(NeuralPaletteError): pass
class AuthenticationError(NeuralPaletteError): pass
class AuthorizationError(NeuralPaletteError): pass
class CircuitOpenError(ExternalAPIError): pass
```

### 2.4 Retry & Backoff

- **Always** use `src/utils/retry.py::retry_with_backoff` for external calls.
- Defaults: `max_retries=3`, `base_delay=1.0s`, `max_delay=60s`, `jitter=True`.
- Exponential: `1s → 2s → 4s → 8s …`
- **Never** retry on `4xx` (except 429) — only on `5xx`, network errors, timeouts.
- **Never** retry `AuthenticationError`, `ValidationError`, `ConfigurationError`.

### 2.5 Circuit Breaker

- All external API clients wrap calls in `src/utils/circuit_breaker.py`.
- Default thresholds: 3 failures in 60s → open for 5 min.
- When open: raise `CircuitOpenError` immediately; do not call upstream.

### 2.6 Logging

- All logs are JSON (structlog + `python-json-logger`).
- Always include: `request_id`, `task_id` (if Celery), `user_id` (if known), `anime_id` (if known).
- Levels:
  - `DEBUG` — verbose, dev-only.
  - `INFO` — lifecycle events (start, complete, queue, cache hit/miss).
  - `WARNING` — recoverable, retried.
  - `ERROR` — operation failed, will DLQ.
  - `CRITICAL` — system integrity at risk (OOM, DB down).

### 2.7 Frontend Error Handling

- Use **error boundaries** at route level (`src/app/read/[id]/[chapter]/error.tsx`).
- Every async fetch wrapped in try/catch; surface user-friendly messages.
- Never show stack traces in production; show generic error + "Retry" button.
- WebSocket reconnect with exponential backoff; show "Reconnecting…" indicator.

---

## 3. Libraries — Use, Avoid, Forbidden

### 3.1 ✅ Use (Approved)

**Backend:**
- `fastapi` — HTTP framework.
- `uvicorn[standard]` — ASGI server.
- `pydantic`, `pydantic-settings` — validation + config.
- `sqlalchemy` (2.0+) — ORM.
- `alembic` — migrations.
- `psycopg2-binary` — Postgres driver.
- `celery` — task queue.
- `redis` (Python client) — broker + cache.
- `structlog`, `python-json-logger` — logging.
- `prometheus-client` — metrics.
- `httpx` — async HTTP client (internal/external).
- `slowapi` — rate limiting.
- `python-multipart` — file uploads.
- `opencv-python` — image processing.
- `torch`, `torchvision` — ML.
- `diffusers`, `transformers`, `accelerate` — diffusion models.
- `peft` — LoRA.
- `scikit-learn` — clustering.
- `numpy`, `pillow` — array/image primitives.
- `pytesseract` — OCR (system dep).
- `psutil` — memory monitoring.
- `pytest`, `pytest-asyncio`, `pytest-cov` — testing.
- `mypy`, `ruff`, `black` — tooling.

**Frontend:**
- `next` (14+) — framework.
- `react` (18+) — UI.
- `typescript` (5+) — types.
- `tailwindcss` (3.4+) — styling.
- `zustand` — UI state.
- `@tanstack/react-query` — server state.
- `clsx`, `tailwind-merge` — class composition.
- `lucide-react` — icons.
- `next-themes` — dark/light mode.
- `vitest`, `@testing-library/react` — unit tests.
- `@playwright/test` — e2e.

### 3.2 ❌ Avoid (Use Only With Justification)

| Library | Reason | Allowed If… |
|---|---|---|
| `flask` | Async story weak. | Never. |
| `django` | Too heavy. | Never for API. |
| `requests` | Sync-only. | `httpx` instead. |
| `pymongo` | Wrong data model. | Never. |
| `SQLAlchemy 1.x` | EOL. | Never. |
| `socket.io` | Overhead. | Never (native WS). |
| `redux`, `redux-toolkit` | Ceremony. | Zustand suffices. |
| `axios` | `fetch` is enough. | Never. |
| `styled-components`, `emotion` | Tailwind wins. | Never. |
| `moment` | Dead. | `date-fns` or `dayjs` if needed. |

### 3.3 🚫 Forbidden (Will Be Reverted)

| Library | Reason |
|---|---|
| `python-jose` (use `pyjwt` instead) | Maintenance issues. |
| `node-fetch` (frontend) | Use native `fetch`. |
| `lodash` (frontend) | Native APIs are enough; import only specific fns if unavoidable. |
| `crypto-js` | Use Web Crypto API. |
| `faker` in production | Use `factory_boy` for tests. |
| `any-typed` packages | Forcing strict TS. |
| TensorFlow / Keras | PyTorch is the standard. |
| `diffusers < 0.21.0` | Known issues. |
| Unmaintained packages (>1y no commit) | Banned — verify on PyPI/npm. |

### 3.4 License Check

- All new dependencies must be **MIT, BSD, Apache 2.0, or ISC**.
- GPL/LGPL require legal review.

---

## 4. AI Agent Boundaries (CRITICAL)

These rules govern the AI assistant (Claude) when working on this repo. They are designed to prevent the model from silently breaking the architecture.

### 4.1 What the AI MUST Do

| # | Rule |
|---|---|
| A1 | **Read first, write second.** Before editing any file, read it in full if it has not been read in this session. |
| A2 | **Update `memory.md` after every meaningful change.** At minimum, update the "Currently working on" line. |
| A3 | **Stay within the architecture.** If a request requires changing `Architecture.md`, stop and ask. |
| A4 | **Match existing code style.** When extending a module, mirror its patterns (naming, error handling, logging). |
| A5 | **Cite feature IDs.** Reference `PRD.md` F-IDs (e.g., `F-1.6`) in commit messages and PR descriptions. |
| A6 | **Prefer the smallest change** that satisfies the request. No drive-by refactors. |
| A7 | **Run linting / type-check / tests** after non-trivial changes. Report pass/fail honestly. |
| A8 | **Use the approved libraries only.** If a task seems to need a banned library, ask first. |
| A9 | **All public functions have docstrings.** No exceptions. |
| A10 | **Never delete or overwrite files** without confirming intent. The harness tracks file state; surface conflicts. |
| A11 | **Never commit secrets** (API keys, passwords, tokens). Use `.env.example` with placeholders. |
| A12 | **All Celery tasks must register their job** in `celery_jobs` table. |
| A13 | **All external HTTP calls must go through the retry + circuit-breaker utils.** No raw `httpx.get` in business logic. |
| A14 | **All new endpoints require OpenAPI metadata** (`summary`, `description`, `tags`). |
| A15 | **All new database tables require an Alembic migration.** No `Base.metadata.create_all()`. |

### 4.2 What the AI MUST NOT Do

| # | Rule |
|---|---|
| B1 | **No silent fallback to banned libraries.** If asked, refuse and propose an alternative. |
| B2 | **No `print()` statements.** Use `structlog`. |
| B3 | **No bare `except:` or `except Exception:` without re-raise.** |
| B4 | **No `TODO` comments left behind.** Either implement or create a tracked task in `memory.md`. |
| B5 | **No business logic in routers.** Routers translate HTTP; services do the work. |
| B6 | **No hardcoded URLs, paths, or secrets** in source. Use config. |
| B7 | **No mutating shared state from Celery tasks** without a lock. |
| B8 | **No synchronous DB calls inside async endpoints.** Use `await session.execute(...)` or run in a threadpool. |
| B9 | **No `git push --force` or `git reset --hard`** to shared branches. |
| B10 | **No editing the canonical docs (`PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`) without explicit permission** — these are user-owned. |
| B11 | **No inventing libraries or APIs** that don't exist. If unsure, WebSearch. |
| B12 | **No skimming tests.** If a test exists, run it. If you can't run it, say so. |
| B13 | **No hallucinating file contents.** If a file is referenced but not yet created, create it; do not pretend it exists. |
| B14 | **No expanding scope.** A request to "fix the panel detector" must not also refactor the whole inference pipeline. |
| B15 | **No production-bound changes** without tests + lint + typecheck passing. |

### 4.3 Required Confirmation Before…

- Deleting a file.
- Modifying `PRD.md`, `Architecture.md`, `rules.md`, `phases.md`, `design.md`, `memory.md` (other than appending/updating `memory.md`).
- Adding a new top-level dependency.
- Changing the database schema (use Alembic).
- Pushing to a remote.
- Touching infrastructure files (`docker-compose.yml`, `Dockerfile`).

### 4.4 Reporting Standard

When completing a task, the AI MUST report:
1. **What was done** (1–3 bullets).
2. **Files changed** (path list).
3. **Verification** (tests run, lint pass/fail).
4. **Open issues** (if any).
5. **Next step** (suggested follow-up).

---

## 5. Standard Snippets (Reference)

### 5.1 Service Module Skeleton

```python
"""
src/services/example.py

Purpose: <one-line description>
PRD: F-X.Y
"""
from __future__ import annotations

import structlog
from src.utils.exceptions import ServiceError

logger = structlog.get_logger()


class ExampleService:
    """<docstring>"""

    def __init__(self, dependency):
        self.dep = dependency

    async def do_thing(self, x: int) -> dict:
        """<docstring with Args/Returns/Raises>"""
        try:
            logger.info("do_thing_started", x=x)
            result = await self.dep.call(x)
            logger.info("do_thing_completed", x=x, result=result)
            return result
        except Exception as e:
            logger.error("do_thing_failed", x=x, error=str(e), exc_info=True)
            raise ServiceError(f"do_thing failed: {e}") from e
```

### 5.2 Router Skeleton

```python
"""
src/routers/example.py

Purpose: HTTP routes for example
"""
from fastapi import APIRouter, Depends, HTTPException
from src.schemas.example import ExampleIn, ExampleOut
from src.services.example import ExampleService

router = APIRouter(prefix="/example", tags=["example"])


@router.get(
    "/{item_id}",
    response_model=ExampleOut,
    summary="Get an example item",
    description="Returns the example item by ID.",
)
async def get_item(item_id: int, service: ExampleService = Depends()) -> ExampleOut:
    try:
        return await service.fetch(item_id)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Item not found")
```

### 5.3 Celery Task Skeleton

```python
"""
src/celery_app/tasks/example.py
PRD: F-X.Y
"""
from celery import shared_task
from celery.utils.log import get_task_logger
import structlog
from src.config.celery import celery_app
from src.config.database import SessionLocal

logger = structlog.get_logger()


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(TransientError,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
)
def example_task(self, item_id: int) -> dict:
    """Task docstring."""
    db = SessionLocal()
    try:
        logger.info("example_task_started", item_id=item_id, task_id=self.request.id)
        # ... do work ...
        logger.info("example_task_completed", item_id=item_id, task_id=self.request.id)
        return {"ok": True}
    except Exception as exc:
        logger.error("example_task_failed", item_id=item_id, error=str(exc))
        # Update celery_jobs table
        raise self.retry(exc=exc)
    finally:
        db.close()
```

---

## 6. Anti-Patterns (Code Smell Hall of Shame)

| Smell | Detection | Fix |
|---|---|---|
| God function | > 80 lines, multiple responsibilities | Split into smaller services. |
| Stringly-typed status | `"passing"`, `"failed"` instead of Enum | Use Python `Enum`. |
| Global mutable state | Module-level dicts/lists | Pass via dependency injection. |
| Naked SQL | Raw strings in Python | Use SQLAlchemy ORM. |
| `time.sleep()` in async | Blocks the event loop | `await asyncio.sleep()`. |
| `try/except: pass` | Silent failure | Log + raise or fix root cause. |
| Magic numbers | `5`, `42` in code | Named constants. |
| `from x import *` | Pollutes namespace | Explicit imports. |
| `// TODO: fix later` | Never fixed | Track in `memory.md`. |
| Massive PRs | > 500 lines | Split. |
| Coupling routers to Celery | Routers enqueue tasks directly | Use a service layer. |

---

## 7. When in Doubt

1. Check `PRD.md` — is the feature listed? (If not, ask.)
2. Check `Architecture.md` — does the design accommodate it? (If not, ask.)
3. Check `phases.md` — are we in the right phase? (If not, ask.)
4. Check `design.md` — does UI match the design system?
5. When all else fails, **ask the user** before writing code.

---

*These rules are the contract between the AI and the codebase. Breaking them is a bug.*
