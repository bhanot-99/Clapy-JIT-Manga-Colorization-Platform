#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────
# restore.sh — roll back the working tree to a previous checkpoint
#
# Usage:
#   ./scripts/restore.sh                       # interactive picker
#   ./scripts/restore.sh <tag>                 # roll back to <tag>
#   ./scripts/restore.sh <tag> --hard          # also wipe untracked + stash
#
# Examples:
#   ./scripts/restore.sh
#   ./scripts/restore.sh cp-p0-end
#   ./scripts/restore.sh cp-p0-end --hard
#
# What it does:
#   1. Verifies <tag> exists locally (or fetches from origin)
#   2. Shows a diff summary of what will be undone
#   3. Asks for confirmation (unless --yes is passed)
#   4. git reset --hard <tag>  (moves HEAD; --hard also wipes untracked)
#   5. Prints a summary of what was undone
#
# WARNING:
#   This rewrites local history. If you've pushed commits past the
#   checkpoint, you'll need:  git push --force-with-lease
#   to push the rolled-back state. The script will warn you.
# ─────────────────────────────────────────────────────────────────────────
set -euo pipefail

# ── arg parsing ───────────────────────────────────────────────────────────
TAG="${1:-}"
HARD="false"
ASSUME_YES="false"

shift || true
while [[ $# -gt 0 ]]; do
  case "$1" in
    --hard)  HARD="true" ;;
    --yes|-y) ASSUME_YES="true" ;;
    -h|--help)
      sed -n '2,22p' "$0"
      exit 0
      ;;
    *) echo "❌ Unknown arg: $1"; exit 1 ;;
  esac
  shift
done

# ── preflight ─────────────────────────────────────────────────────────────
REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "❌ Not inside a git repository."
  exit 1
fi

# ── pick tag if not provided ──────────────────────────────────────────────
if [[ -z "$TAG" ]]; then
  echo "Available checkpoints (most recent first):"
  echo ""
  # List checkpoint tags, newest at top
  git tag -l 'cp-*' --sort=-creatordate | nl -ba | sed 's/^/  /'
  echo ""
  read -r -p "Enter tag to restore: " TAG
  if [[ -z "$TAG" ]]; then
    echo "Aborted."
    exit 1
  fi
fi

# Try to fetch the tag from origin if it doesn't exist locally
if ! git rev-parse "$TAG" >/dev/null 2>&1; then
  if git remote get-url origin >/dev/null 2>&1; then
    echo "→ Tag $TAG not found locally; fetching from origin..."
    git fetch origin "refs/tags/${TAG}:refs/tags/${TAG}" || {
      echo "❌ Tag $TAG does not exist locally or on origin."
      exit 1
    }
  else
    echo "❌ Tag $TAG does not exist and no remote configured."
    exit 1
  fi
fi

# ── show what will change ────────────────────────────────────────────────
TARGET_COMMIT="$(git rev-parse "$TAG")"
TARGET_SHORT="$(git rev-parse --short "$TAG")"
CURRENT_COMMIT="$(git rev-parse HEAD)"
CURRENT_SHORT="$(git rev-parse --short HEAD)"

# Count how many commits would be undone
COMMITS_UNDONE="$(git rev-list --count "${TARGET_COMMIT}..HEAD")"

# Check if there are uncommitted changes
DIRTY=""
if ! git diff --quiet || ! git diff --cached --quiet; then
  DIRTY=" (uncommitted changes present — will be lost)"
fi
UNTRACKED_COUNT="$(git ls-files --others --exclude-standard | wc -l | tr -d ' ')"

# Check if we'd be moving the branch pointer backwards
BRANCH="$(git symbolic-ref --short HEAD 2>/dev/null || echo 'detached')"

# Detect if commits to be undone have been pushed
PUSHED_WARNING=""
if git rev-parse --abbrev-ref --symbolic-full-name '@{u}' >/dev/null 2>&1; then
  UPSTREAM="$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}')"
  if git rev-parse "$UPSTREAM" >/dev/null 2>&1; then
    PUSHED_COMMIT_COUNT="$(git rev-list --count "${UPSTREAM}..HEAD")"
    if [[ "$PUSHED_COMMIT_COUNT" -gt 0 ]]; then
      PUSHED_WARNING="⚠️  $PUSHED_COMMIT_COUNT commit(s) ahead of $UPSTREAM will be lost on next push."
    fi
  fi
fi

# ── confirm ───────────────────────────────────────────────────────────────
echo ""
echo "┌─────────────────────────────────────────────────────────────┐"
echo "│  Restore plan                                                │"
echo "├─────────────────────────────────────────────────────────────┤"
echo "│  current:    $CURRENT_SHORT  on $BRANCH"
echo "│  target:     $TARGET_SHORT  ($TAG)"
echo "│  commits to undo:  $COMMITS_UNDONE"
echo "│  uncommitted:      $DIRTY"
echo "│  untracked files:  $UNTRACKED_COUNT"
if [[ "$HARD" == "true" ]]; then
  echo "│  mode:        HARD (will also delete untracked files)"
else
  echo "│  mode:        SOFT (untracked files will be preserved)"
fi
echo "└─────────────────────────────────────────────────────────────┘"
if [[ -n "$PUSHED_WARNING" ]]; then
  echo ""
  echo "$PUSHED_WARNING"
  echo "   After restore you may need:  git push --force-with-lease"
fi
echo ""

if [[ "$ASSUME_YES" != "true" ]]; then
  read -r -p "Proceed with restore? [y/N] " CONFIRM
  if [[ "$CONFIRM" != "y" && "$CONFIRM" != "Y" ]]; then
    echo "Aborted."
    exit 0
  fi
fi

# ── stash uncommitted if soft mode ────────────────────────────────────────
STASH_CREATED="false"
if [[ "$HARD" != "true" ]] && (! git diff --quiet || ! git diff --cached --quiet); then
  echo "→ Stashing uncommitted changes (soft mode)..."
  git stash push -u -m "auto-stash from restore.sh to $TAG @ $(date -u +%Y%m%dT%H%M%SZ)"
  STASH_CREATED="true"
fi

# ── reset to target ───────────────────────────────────────────────────────
echo "→ git reset --hard $TAG"
git reset --hard "$TAG"

# ── optionally clean untracked ───────────────────────────────────────────
if [[ "$HARD" == "true" ]] && [[ "$UNTRACKED_COUNT" -gt 0 ]]; then
  echo "→ Removing $UNTRACKED_COUNT untracked file(s)..."
  git clean -fd
fi

# ── restore tarball contents if present ───────────────────────────────────
TARBALL="checkpoints/${TAG}.tar.gz"
if [[ -f "$TARBALL" ]] && [[ "$HARD" == "true" ]]; then
  echo "→ Extracting local-only files from $TARBALL (overwriting tracked files is fine)..."
  tar -xzf "$TARBALL" -C "$REPO_ROOT"
fi

# ── summary ───────────────────────────────────────────────────────────────
echo ""
echo "✅ Restored to $TAG ($TARGET_SHORT)"
echo "   branch:    $BRANCH"
echo "   undone:    $COMMITS_UNDONE commit(s)"
if [[ "$STASH_CREATED" == "true" ]]; then
  echo "   stashed:   yes (recover with: git stash pop)"
fi
if [[ "$HARD" == "true" ]]; then
  echo "   untracked: wiped"
fi
echo ""
echo "   To verify:  git log --oneline -5"
echo "   To undo restore:  git reflog (find previous HEAD, then git reset --hard <sha>)"
