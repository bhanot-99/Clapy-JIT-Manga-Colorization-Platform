#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────
# db_backup.sh — dump the running Postgres container to a local file.
#
# Usage:
#   ./scripts/db_backup.sh                 # dump to backups/<db>_<ts>.dump
#   ./scripts/db_backup.sh --out FILE      # dump to a specific path
#
# What it does:
#   1. Confirms the `clapy-postgres` container is up and healthy.
#   2. Runs `pg_dump -Fc` (custom format: compressed, supports selective
#      restore and parallel restore) *inside* the container, streaming the
#      dump to a file on the host — no local `pg_dump` binary needed, no
#      credentials leave the container's own environment.
#   3. Prints the resulting file size and path.
#
# Config (env, matching infra/docker-compose.yml's own defaults):
#   POSTGRES_USER, POSTGRES_DB, POSTGRES_CONTAINER
#
# NOT covered by this script (see docs/RUNBOOK.md §9 for the honest scope):
#   point-in-time recovery (no WAL archiving configured), automated/
#   scheduled backups (this is a manual, on-demand tool), off-host storage
#   (dumps land in ./backups/, which is gitignored and local-disk-only —
#   copying them somewhere durable before a real incident is on you).
# ─────────────────────────────────────────────────────────────────────────
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

POSTGRES_USER="${POSTGRES_USER:-neural_palette}"
POSTGRES_DB="${POSTGRES_DB:-neural_palette_dev}"
POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-clapy-postgres}"
BACKUP_DIR="$REPO_ROOT/backups"

OUT_FILE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out)
      OUT_FILE="$2"
      shift 2
      ;;
    -h|--help)
      sed -n '2,25p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown arg: $1" >&2
      exit 1
      ;;
  esac
done

if ! docker inspect -f '{{.State.Health.Status}}' "$POSTGRES_CONTAINER" >/dev/null 2>&1; then
  echo "Container '$POSTGRES_CONTAINER' is not running. Start it with:" >&2
  echo "  make dev-up   (or: ./scripts/run_all.sh)" >&2
  exit 1
fi

status="$(docker inspect -f '{{.State.Health.Status}}' "$POSTGRES_CONTAINER")"
if [[ "$status" != "healthy" ]]; then
  echo "Container '$POSTGRES_CONTAINER' is not healthy (status: $status)." >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
if [[ -z "$OUT_FILE" ]]; then
  TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
  OUT_FILE="$BACKUP_DIR/${POSTGRES_DB}_${TIMESTAMP}.dump"
fi

echo "→ Dumping '$POSTGRES_DB' from $POSTGRES_CONTAINER..."
docker exec "$POSTGRES_CONTAINER" pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$OUT_FILE"

SIZE="$(du -h "$OUT_FILE" | cut -f1)"
echo "✓ Backup written: $OUT_FILE ($SIZE)"
echo ""
echo "  Restore with:  ./scripts/db_restore.sh $OUT_FILE"
