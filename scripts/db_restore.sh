#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────
# db_restore.sh — restore a pg_dump custom-format file into the running
# Postgres container, overwriting the current database contents.
#
# Usage:
#   ./scripts/db_restore.sh                     # interactive picker (backups/*.dump)
#   ./scripts/db_restore.sh <file>               # restore a specific dump
#   ./scripts/db_restore.sh <file> --yes         # skip confirmation
#
# What it does:
#   1. Confirms the `clapy-postgres` container is up and healthy.
#   2. Shows what will happen and asks for confirmation (unless --yes).
#   3. Streams the dump file into `pg_restore --clean --if-exists
#      --no-owner` inside the container — drops and recreates every object
#      the dump contains, then repopulates it. Anything currently in the
#      database that ISN'T in the dump is left alone (this is object-level
#      restore, not a full cluster wipe).
#
# WARNING: this overwrites live data with the dump's contents. There is no
# undo except restoring a different (e.g. more recent) dump.
# ─────────────────────────────────────────────────────────────────────────
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

POSTGRES_USER="${POSTGRES_USER:-neural_palette}"
POSTGRES_DB="${POSTGRES_DB:-neural_palette_dev}"
POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-clapy-postgres}"
BACKUP_DIR="$REPO_ROOT/backups"

FILE="${1:-}"
ASSUME_YES="false"
shift || true
while [[ $# -gt 0 ]]; do
  case "$1" in
    --yes|-y) ASSUME_YES="true" ;;
    -h|--help)
      sed -n '2,22p' "$0"
      exit 0
      ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
  shift
done

if [[ -z "$FILE" ]]; then
  echo "Available backups (newest first):"
  echo ""
  # shellcheck disable=SC2012
  ls -t "$BACKUP_DIR"/*.dump 2>/dev/null | nl -ba | sed 's/^/  /' || {
    echo "  (none found in $BACKUP_DIR)"
    exit 1
  }
  echo ""
  read -r -p "Enter path to restore: " FILE
  if [[ -z "$FILE" ]]; then
    echo "Aborted."
    exit 1
  fi
fi

if [[ ! -f "$FILE" ]]; then
  echo "File not found: $FILE" >&2
  exit 1
fi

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

echo ""
echo "┌─────────────────────────────────────────────────────────────┐"
echo "│  Restore plan                                                │"
echo "├─────────────────────────────────────────────────────────────┤"
echo "│  file:       $FILE"
echo "│  target db:  $POSTGRES_DB (in $POSTGRES_CONTAINER)"
echo "│  mode:       --clean --if-exists --no-owner (drops + recreates"
echo "│              every object the dump contains)"
echo "└─────────────────────────────────────────────────────────────┘"
echo ""

if [[ "$ASSUME_YES" != "true" ]]; then
  read -r -p "This will overwrite current data with the dump. Proceed? [y/N] " CONFIRM
  if [[ "$CONFIRM" != "y" && "$CONFIRM" != "Y" ]]; then
    echo "Aborted."
    exit 0
  fi
fi

echo "→ Restoring into '$POSTGRES_DB'..."
docker exec -i "$POSTGRES_CONTAINER" pg_restore \
  -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  --clean --if-exists --no-owner --no-privileges \
  < "$FILE"

echo "✓ Restore complete."
echo ""
echo "  Verify with:  docker exec $POSTGRES_CONTAINER psql -U $POSTGRES_USER -d $POSTGRES_DB -c '\\dt'"
