# Neural Palette — developer entrypoints.
#
# Convenience targets for the most common workflows. Every target
# should be self-documenting via `make help`.

.PHONY: help dev-up dev-down dev-backend dev-frontend dev-logs dev-ps \
        dev-worker-high dev-worker-low dev-worker-extraction dev-beat \
        lint lint-backend lint-frontend format test test-backend test-frontend \
        typecheck test-coverage migrate clean install install-backend install-frontend \
        checkpoint restore export-openapi db-backup db-restore seed-db

# ── config ────────────────────────────────────────────────────────────────
COMPOSE        := docker compose -f infra/docker-compose.yml
PYTHON         := python3
PIP            := $(PYTHON) -m pip
NPM            := npm
# Per-queue Celery worker concurrency (Phase 5.8, Architecture.md §7's 70/30 split).
# Keep in sync with Settings.celery_{high,low,extraction}_queue_concurrency defaults.
CELERY_HIGH_CONCURRENCY       ?= 4
CELERY_LOW_CONCURRENCY        ?= 2
CELERY_EXTRACTION_CONCURRENCY ?= 1

# ── help ─────────────────────────────────────────────────────────────────
help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage: make \033[36m<target>\033[0m\n\nTargets:\n"} \
	  /^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo ""

# ── environment ──────────────────────────────────────────────────────────
install: install-backend install-frontend ## Install backend + frontend dependencies
install-backend: ## Install Python deps (uses pip; for Poetry use `poetry install` in backend/)
	cd backend && $(PIP) install -e ".[dev]" && $(MAKE) -C .. fix-opencv
install-frontend: ## Install Node deps
	cd frontend && $(NPM) install

# `ultralytics` hard-requires the GUI `opencv-python` with no headless extra.
# Both packages install to the same `cv2/` import path, so whichever lands
# last wins and any install can silently replace the headless build this
# project declares in pyproject.toml. Poetry cannot exclude a named
# transitive dependency, so reclaiming it afterwards is the only fix.
# Run this after EVERY `poetry install` / `pip install` in backend/.
# The resulting `pip check` warning ("ultralytics requires opencv-python")
# is cosmetic — ultralytics only ever calls `import cv2`.
fix-opencv: ## Reclaim the headless OpenCV build after any dependency install
	cd backend && .venv/bin/pip uninstall -y opencv-python 2>/dev/null || true
	cd backend && .venv/bin/pip install --force-reinstall --no-deps "opencv-python-headless>=4.8,<5"
	@cd backend && .venv/bin/python -c "import cv2; print('cv2 reclaimed:', cv2.__version__)"

# ── dev stack ────────────────────────────────────────────────────────────
dev-up: ## Start local infra (postgres, redis, prometheus, grafana, pgadmin)
	@if command -v docker >/dev/null 2>&1; then \
	  $(COMPOSE) --env-file infra/.env.example up -d; \
	  echo "✓ Infra up. Postgres: 5432  Redis: 6379  Prometheus: 9090  Grafana: 3001  pgAdmin: 5050"; \
	else \
	  echo "✗ docker not found. Install Docker, or run postgres+redis natively."; \
	  exit 1; \
	fi
dev-down: ## Stop local infra
	$(COMPOSE) down
dev-logs: ## Tail local infra logs
	$(COMPOSE) logs -f
dev-ps: ## Show local infra container status
	$(COMPOSE) ps

dev-backend: ## Run FastAPI dev server on :8000
	cd backend && $(PYTHON) -m uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend: ## Run Next.js dev server on :3000
	cd frontend && $(NPM) run dev

dev-worker-high: ## Run the high-priority Celery worker (current chapter, 70% GPU share)
	cd backend && $(PYTHON) -m celery -A src.config.celery.celery_app worker \
	  -Q high --concurrency=$(CELERY_HIGH_CONCURRENCY) -l info
dev-worker-low: ## Run the low-priority Celery worker (lookahead ch N+1..N+5, 30% GPU share)
	cd backend && $(PYTHON) -m celery -A src.config.celery.celery_app worker \
	  -Q low --concurrency=$(CELERY_LOW_CONCURRENCY) -l info
dev-worker-extraction: ## Run the off-peak DNA extraction Celery worker
	cd backend && $(PYTHON) -m celery -A src.config.celery.celery_app worker \
	  -Q extraction --concurrency=$(CELERY_EXTRACTION_CONCURRENCY) -l info
dev-beat: ## Run the Celery beat scheduler (daily DNA extraction dispatch cron)
	cd backend && $(PYTHON) -m celery -A src.config.celery.celery_app beat -l info

# ── quality ──────────────────────────────────────────────────────────────
lint: lint-backend lint-frontend ## Lint backend + frontend
lint-backend: ## Ruff + black --check on backend
	cd backend && $(PYTHON) -m ruff check src tests && $(PYTHON) -m black --check src tests
lint-frontend: ## ESLint on frontend
	cd frontend && $(NPM) run lint

format: ## Auto-format backend (black) + frontend (prettier)
	cd backend && $(PYTHON) -m black src tests
	cd frontend && $(NPM) run format

typecheck: ## mypy (backend) + tsc (frontend)
	cd backend && $(PYTHON) -m mypy src
	cd frontend && $(NPM) run typecheck

test: test-backend test-frontend ## Run all tests
test-backend: ## Run pytest in backend
	cd backend && $(PYTHON) -m pytest
test-frontend: ## Run vitest in frontend
	cd frontend && $(NPM) test
test-coverage: ## Backend coverage report
	cd backend && $(PYTHON) -m pytest --cov=src --cov-report=term-missing --cov-report=html

# ── db ───────────────────────────────────────────────────────────────────
migrate: ## Apply Alembic migrations (Phase 1+)
	cd backend && $(PYTHON) -m alembic upgrade head
db-backup: ## Dump the running Postgres container to backups/ (P10.5)
	./scripts/db_backup.sh
db-restore: ## Restore a Postgres dump — usage: make db-restore FILE=backups/foo.dump
	./scripts/db_restore.sh $(FILE)
seed-db: ## Populate demo data — 5 real MangaDex titles, 3 chapters warmed each (P10.9)
	cd backend && $(PYTHON) ../scripts/seed_db.py

# ── docs ─────────────────────────────────────────────────────────────────
export-openapi: ## Export the FastAPI OpenAPI schema to docs/openapi.json (P6.17)
	$(PYTHON) scripts/export_openapi.py

# ── checkpoints ──────────────────────────────────────────────────────────
checkpoint: ## Create a checkpoint — usage: make checkpoint PHASE=p0 NOTE="scaffold done"
	@if [ -z "$(PHASE)" ]; then echo "Usage: make checkpoint PHASE=p0 [NOTE=...]"; exit 1; fi
	./scripts/checkpoint.sh $(PHASE) "$(NOTE)"

restore: ## Restore a checkpoint — usage: make restore TAG=cp-p0-end
	@if [ -z "$(TAG)" ]; then echo "Usage: make restore TAG=cp-p0-end"; exit 1; fi
	./scripts/restore.sh $(TAG) --hard

# ── housekeeping ─────────────────────────────────────────────────────────
clean: ## Remove caches and build artifacts
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache backend/.coverage backend/htmlcov
	rm -rf frontend/.next frontend/.turbo frontend/coverage frontend/playwright-report
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
