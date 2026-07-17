#!/usr/bin/env bash
# dev_up.sh — bring up the local development stack.
#
# Without docker: prints instructions for running postgres+redis natively.
# With docker:    spins up infra/, then optionally starts backend+frontend.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "→ Starting local infra (postgres, redis, prometheus, grafana, pgadmin)..."
  docker compose -f infra/docker-compose.yml --env-file infra/.env.example up -d
  echo ""
  echo "✓ Infra up. Ports:"
  echo "    postgres    :5432"
  echo "    redis       :6379"
  echo "    prometheus  :9090"
  echo "    grafana     :3001   (admin / admin)"
  echo "    pgadmin     :5050   (admin@local.dev / admin)"
  echo ""
  echo "→ Next steps:"
  echo "    make dev-backend    (terminal 1)"
  echo "    make dev-frontend   (terminal 2)"
else
  echo "✗ Docker not available."
  echo "  Install postgres-15 and redis-7 natively, then start them on default ports."
fi
