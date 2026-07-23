#!/usr/bin/env bash
# scripts/run_all.sh — bring up the whole local stack in one command:
# Postgres + Redis, the FastAPI backend, a Celery worker (high/low/extraction
# queues), and the Next.js frontend.
#
# Always stops anything already running on its ports/processes first (via
# stop_all.sh), so re-running this after a crashed or stale previous run
# just works instead of failing on "address already in use."
#
# Usage: ./scripts/run_all.sh
# Stop:  ./scripts/stop_all.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
LOG_DIR="$REPO_ROOT/.run"
mkdir -p "$LOG_DIR"

echo "→ Clearing anything already running (ports $BACKEND_PORT/$FRONTEND_PORT, Celery worker)..."
"$REPO_ROOT/scripts/stop_all.sh" || true
echo ""

# ── infra: Postgres + Redis ──────────────────────────────────────────────
echo "→ Starting Postgres + Redis..."
docker compose -f infra/docker-compose.yml up -d postgres redis

echo "  Waiting for both to report healthy..."
for _ in $(seq 1 30); do
  pg_status=$(docker inspect -f '{{.State.Health.Status}}' clapy-postgres 2>/dev/null || echo "starting")
  redis_status=$(docker inspect -f '{{.State.Health.Status}}' clapy-redis 2>/dev/null || echo "starting")
  [ "$pg_status" = "healthy" ] && [ "$redis_status" = "healthy" ] && break
  sleep 1
done
if [ "$pg_status" != "healthy" ] || [ "$redis_status" != "healthy" ]; then
  echo "✗ Postgres/Redis did not report healthy in time (postgres=$pg_status redis=$redis_status)."
  exit 1
fi
echo "✓ Infra up (postgres:5432, redis:6379)."
echo ""

# ── backend: FastAPI ─────────────────────────────────────────────────────
echo "→ Starting backend..."
(
  cd "$REPO_ROOT/backend"
  source .venv/bin/activate
  alembic upgrade head
  nohup uvicorn src.main:app --host 0.0.0.0 --port "$BACKEND_PORT" \
    > "$LOG_DIR/backend.log" 2>&1 &
  echo $! > "$LOG_DIR/backend.pid"
)

echo "  Waiting for the backend to respond..."
for _ in $(seq 1 30); do
  curl -sf "http://localhost:$BACKEND_PORT/health/full" > /dev/null 2>&1 && break
  sleep 1
done
if ! curl -sf "http://localhost:$BACKEND_PORT/health/full" > /dev/null 2>&1; then
  echo "✗ Backend did not come up — see $LOG_DIR/backend.log"
  exit 1
fi
echo "✓ Backend up: http://localhost:$BACKEND_PORT (docs: /docs)"
echo ""

# ── Celery worker (high, low, extraction queues) ─────────────────────────
echo "→ Starting Celery worker..."
(
  cd "$REPO_ROOT/backend"
  source .venv/bin/activate
  nohup celery -A src.config.celery.celery_app worker -Q high,low,extraction \
    -l info --concurrency=2 > "$LOG_DIR/celery.log" 2>&1 &
  echo $! > "$LOG_DIR/celery.pid"
)
sleep 3
echo "✓ Celery worker started (log: $LOG_DIR/celery.log) — note: it will pick up"
echo "  dispatched jobs but fail at the real-GPU-inference step; no model weights"
echo "  are configured in this environment (see Open Issue #11 in memory.md)."
echo ""

# ── frontend: Next.js ─────────────────────────────────────────────────────
echo "→ Starting frontend..."
(
  cd "$REPO_ROOT/frontend"
  nohup npm run dev -- -p "$FRONTEND_PORT" > "$LOG_DIR/frontend.log" 2>&1 &
  echo $! > "$LOG_DIR/frontend.pid"
)

echo "  Waiting for the frontend to respond..."
for _ in $(seq 1 40); do
  curl -sf "http://localhost:$FRONTEND_PORT" > /dev/null 2>&1 && break
  sleep 1
done
if ! curl -sf "http://localhost:$FRONTEND_PORT" > /dev/null 2>&1; then
  echo "✗ Frontend did not come up — see $LOG_DIR/frontend.log"
  exit 1
fi
echo "✓ Frontend up: http://localhost:$FRONTEND_PORT"
echo ""

echo "=================================================================="
echo " Everything is running:"
echo "   Frontend   http://localhost:$FRONTEND_PORT"
echo "   Backend    http://localhost:$BACKEND_PORT   (docs: /docs)"
echo "   Postgres   localhost:5432"
echo "   Redis      localhost:6379"
echo "=================================================================="
echo " Logs: $LOG_DIR/{backend,celery,frontend}.log"
echo " Stop: ./scripts/stop_all.sh"
