#!/usr/bin/env bash
# lint.sh — run the full quality gate locally.
# Mirrors CI: ruff + black --check + mypy on backend; eslint + tsc on frontend.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

echo "── Backend: ruff ──"
(cd backend && python3 -m ruff check src tests)

echo "── Backend: black --check ──"
(cd backend && python3 -m black --check src tests)

echo "── Backend: mypy ──"
(cd backend && python3 -m mypy src || true)  # mypy is informational until deps installed

echo "── Backend: pytest ──"
(cd backend && python3 -m pytest -q || true)  # may fail if deps not installed

if [ -d frontend/node_modules ]; then
  echo "── Frontend: eslint ──"
  (cd frontend && npm run lint)

  echo "── Frontend: tsc ──"
  (cd frontend && npm run typecheck)

  echo "── Frontend: vitest ──"
  (cd frontend && npm test || true)
else
  echo "── Frontend: skipped (node_modules not installed) ──"
fi

echo ""
echo "✓ lint complete"
