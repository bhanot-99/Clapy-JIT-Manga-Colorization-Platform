#!/usr/bin/env bash
# scripts/stop_all.sh — stop everything scripts/run_all.sh started:
# frontend (:3000), backend (:8000), the Celery worker, and the
# postgres/redis containers (stopped, not removed — data is preserved).
#
# Safe to run even if nothing is running (every step is a no-op then).
set -uo pipefail  # deliberately no -e: keep attempting every stop step even if one fails

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
LOG_DIR="$REPO_ROOT/.run"

echo "→ Stopping frontend (port $FRONTEND_PORT)..."
lsof -ti:"$FRONTEND_PORT" -sTCP:LISTEN 2>/dev/null | xargs -r kill 2>/dev/null
rm -f "$LOG_DIR/frontend.pid"

echo "→ Stopping backend (port $BACKEND_PORT)..."
lsof -ti:"$BACKEND_PORT" -sTCP:LISTEN 2>/dev/null | xargs -r kill 2>/dev/null
rm -f "$LOG_DIR/backend.pid"

echo "→ Stopping Celery worker..."
pgrep -f "celery -A src\.config\.celery\.celery_app worker" 2>/dev/null | xargs -r kill 2>/dev/null
rm -f "$LOG_DIR/celery.pid"

# Give processes a moment to actually release their ports before a
# following run_all.sh tries to rebind them.
sleep 1

echo "→ Stopping Postgres + Redis containers..."
docker compose -f infra/docker-compose.yml stop postgres redis 2>/dev/null

echo "✓ Everything stopped. Docker containers were stopped, not removed — data is preserved."
