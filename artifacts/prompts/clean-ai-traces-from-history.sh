#!/usr/bin/env bash
# Rewrites git history to strip AI-tell traces from commit messages:
# - "Co-Authored-By: Claude ..." trailers
# - "Generated with Claude Code" / "🤖 Generated with ..." lines
# - "As an AI..." style lines
# Requires python3; uses git-filter-repo when installed, git filter-branch otherwise.
# Usage: run from inside the target repo.
#   ./clean-ai-traces-from-history.sh            (rewrite current branch only)
#   ./clean-ai-traces-from-history.sh --all      (rewrite all branches and tags)
#
# DESTRUCTIVE: rewrites commit hashes on every touched commit.
# - Backs up each rewritten ref first (backup/pre-ai-cleanup-<timestamp>/heads/<branch>).
# - Requires force-push afterwards; anyone else with a clone must re-clone or hard-reset.
# - Do not run this on a shared branch without warning collaborators first.

set -euo pipefail

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Error: not inside a git repository." >&2
  exit 1
fi

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Error: working tree is not clean. Commit or stash changes first." >&2
  exit 1
fi

SCOPE="${1:-}"
CURRENT_BRANCH="$(git symbolic-ref --short HEAD)"
if [[ "$SCOPE" == "--all" ]]; then
  REFS="$(git for-each-ref --format='%(refname)' refs/heads refs/tags | grep -v '^refs/heads/backup/')"
else
  REFS="refs/heads/$CURRENT_BRANCH"
fi

# Ref names cannot contain spaces or glob characters, so $REFS is safe to split unquoted.
BACKUP="backup/pre-ai-cleanup-$(date +%Y%m%d%H%M%S)"
for ref in $REFS; do
  git update-ref "refs/heads/$BACKUP/${ref#refs/}" "$ref^{commit}"
done
echo "Backup created: $BACKUP/"

export TRACE_PATTERN='^(Co-Authored-By:.*\b(Claude|Anthropic|AI)\b.*|\xf0\x9f\xa4\x96 ?Generated with.*|Generated with .*\b(Claude|AI)\b.*|As an AI\b.*|\[AI\].*)\n?'
CLEAN_MESSAGE='re.sub(os.environb[b"TRACE_PATTERN"], b"", message, flags=re.I | re.M).strip() + b"\n"'

if command -v git-filter-repo >/dev/null 2>&1; then
  echo "Using git-filter-repo."
  # --refs also keeps the origin remote, which a full filter-repo run deletes.
  git filter-repo --force --refs $REFS --message-callback "import os, re
return $CLEAN_MESSAGE"
else
  echo "git-filter-repo not found, falling back to 'git filter-branch' (slower, legacy)."
  echo "Tip: install git-filter-repo for a faster/safer rewrite: brew install git-filter-repo"
  export FILTER_BRANCH_SQUELCH_WARNING=1
  export MSG_FILTER="import os, re, sys
message = sys.stdin.buffer.read()
sys.stdout.buffer.write($CLEAN_MESSAGE)"
  git filter-branch --force --msg-filter 'python3 -c "$MSG_FILTER"' --tag-name-filter cat -- $REFS
fi

echo ""
echo "Done. Review the rewritten history:"
echo "  git log --oneline -20"
echo ""
echo "If it looks correct, push it:"
for ref in $REFS; do
  case "$ref" in
    refs/tags/*) echo "  git push --force origin $ref" ;;
    *) echo "  git push --force-with-lease origin $ref" ;;
  esac
done
echo ""
echo "If something went wrong, restore with:"
echo "  git reset --hard $BACKUP/heads/$CURRENT_BRANCH"
