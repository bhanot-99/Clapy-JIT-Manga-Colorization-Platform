#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────
# checkpoint.sh — create a restorable snapshot of the working tree
#
# Usage:
#   ./scripts/checkpoint.sh <phase> [note]
#
# Examples:
#   ./scripts/checkpoint.sh p0
#   ./scripts/checkpoint.sh p0 "scaffold + first FastAPI route green"
#   ./scripts/checkpoint.sh manual "before risky refactor of panel detector"
#
# What it does:
#   1. Verifies a clean working tree (or auto-commits pending changes with the note)
#   2. Creates an annotated git tag: cp-<phase>-end  (or cp-manual-<utc-ts>)
#   3. Writes a manifest JSON to checkpoints/<tag>.json
#   4. Creates a tarball at checkpoints/<tag>.tar.gz (excludes heavy/build dirs)
#   5. Pushes the tag to the configured remote (if any)
#   6. Prints a one-line summary
# ─────────────────────────────────────────────────────────────────────────
set -euo pipefail

# ── args ──────────────────────────────────────────────────────────────────
if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <phase|manual> [note]"
  echo "  phase : e.g. p0, p1, p2, ... p9"
  echo "  manual: ad-hoc save, uses UTC timestamp in tag"
  echo "  note  : commit message (required for 'manual', optional for phase)"
  exit 1
fi

PHASE="$1"
NOTE="${2:-}"

# ── preflight ─────────────────────────────────────────────────────────────
REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "❌ Not inside a git repository."
  exit 1
fi

# Sanity check: phase arg must look like p0..p9 or "manual"
if [[ "$PHASE" == "manual" ]]; then
  if [[ -z "$NOTE" ]]; then
    echo "❌ 'manual' requires a note describing the save point."
    echo "   Example: $0 manual \"before risky refactor of panel detector\""
    exit 1
  fi
  TAG="cp-manual-$(date -u +%Y%m%dT%H%M%SZ)"
elif [[ "$PHASE" =~ ^p([0-9])$ ]]; then
  TAG="cp-p${BASH_REMATCH[1]}-end"
else
  echo "❌ Phase must be p0..p9 or 'manual' (got: $PHASE)"
  exit 1
fi

# Refuse to clobber an existing tag without --force
if git rev-parse "$TAG" >/dev/null 2>&1; then
  echo "❌ Tag $TAG already exists."
  echo "   To replace it, delete it first:  git tag -d $TAG"
  exit 1
fi

# Default commit message
if [[ -z "$NOTE" ]]; then
  NOTE="checkpoint: end of $PHASE"
fi

# ── auto-commit pending changes ───────────────────────────────────────────
if ! git diff --quiet || ! git diff --cached --quiet || [[ -n "$(git ls-files --others --exclude-standard)" ]]; then
  echo "→ Staging all working-tree changes..."
  git add -A
  if git diff --cached --quiet; then
    echo "ℹ️  Nothing to commit; using HEAD as checkpoint target."
  else
    echo "→ Committing with message: $NOTE"
    git commit -m "$NOTE"
  fi
else
  echo "ℹ️  Working tree clean; using HEAD as checkpoint target."
fi

# ── create tag ────────────────────────────────────────────────────────────
COMMIT="$(git rev-parse HEAD)"
SHORT_COMMIT="$(git rev-parse --short HEAD)"
echo "→ Creating annotated tag $TAG at $SHORT_COMMIT"
git tag -a "$TAG" -m "$NOTE"

# ── write manifest ────────────────────────────────────────────────────────
mkdir -p checkpoints
MANIFEST="checkpoints/${TAG}.json"
TIMESTAMP_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Read tree stats
FILE_COUNT="$(git ls-tree -r HEAD | wc -l | tr -d ' ')"
BRANCH="$(git symbolic-ref --short HEAD 2>/dev/null || echo 'detached')"
REMOTE="$(git remote get-url origin 2>/dev/null || echo 'none')"

cat > "$MANIFEST" <<EOF
{
  "tag": "$TAG",
  "commit": "$COMMIT",
  "short_commit": "$SHORT_COMMIT",
  "branch": "$BRANCH",
  "remote": "$REMOTE",
  "phase": "$PHASE",
  "note": "$NOTE",
  "created_utc": "$TIMESTAMP_UTC",
  "file_count": $FILE_COUNT,
  "tarball": "${TAG}.tar.gz"
}
EOF
echo "→ Wrote manifest: $MANIFEST"

# ── create tarball ────────────────────────────────────────────────────────
TARBALL="checkpoints/${TAG}.tar.gz"
echo "→ Creating tarball (excluded: .git, node_modules, .venv, __pycache__, checkpoints):"
tar \
  --exclude='.git' \
  --exclude='node_modules' \
  --exclude='.venv' \
  --exclude='venv' \
  --exclude='__pycache__' \
  --exclude='.pytest_cache' \
  --exclude='.mypy_cache' \
  --exclude='.ruff_cache' \
  --exclude='.next' \
  --exclude='.turbo' \
  --exclude='checkpoints' \
  --exclude='*.log' \
  --exclude='.env' \
  --exclude='.env.*' \
  --exclude='!*.example' \
  -czf "$TARBALL" \
  -C "$REPO_ROOT" \
  .
echo "→ Wrote tarball: $TARBALL ($(du -h "$TARBALL" | cut -f1))"

# ── push tag if remote exists ─────────────────────────────────────────────
if git remote get-url origin >/dev/null 2>&1; then
  echo "→ Pushing tag $TAG to origin..."
  git push origin "$TAG" || echo "⚠️  Tag push failed (you can retry with: git push origin $TAG)"
else
  echo "ℹ️  No remote configured; tag is local only."
fi

# ── summary ───────────────────────────────────────────────────────────────
echo ""
echo "✅ Checkpoint created"
echo "   tag:      $TAG"
echo "   commit:   $SHORT_COMMIT"
echo "   branch:   $BRANCH"
echo "   note:     $NOTE"
echo "   manifest: $MANIFEST"
echo "   tarball:  $TARBALL"
echo ""
echo "   To roll back:  ./scripts/restore.sh $TAG"
