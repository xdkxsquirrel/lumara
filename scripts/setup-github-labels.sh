#!/usr/bin/env bash
# Idempotently creates the canonical AI_Default GitHub Issue label taxonomy via gh CLI.
# Usage: ./scripts/setup-github-labels.sh [--repo OWNER/REPO]

set -euo pipefail

REPO_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo)
      REPO_ARGS=("--repo" "$2")
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

# Verify GitHub CLI is installed before attempting label updates.
if ! command -v gh >/dev/null 2>&1; then
  echo "[FAIL] GitHub CLI (gh) is not installed or not on PATH." >&2
  exit 1
fi

create_label() {
  local name="$1"
  local color="$2"
  local desc="$3"
  gh label create "${name}" --color "${color}" --description "${desc}" --force "${REPO_ARGS[@]}"
}

create_label "agent-task"         "1D76DB" "Atomic work item governed by AGENTS.md"
create_label "status:todo"        "EDEDED" "Queued task not yet started"
create_label "status:in-progress" "FBCA04" "Locked and actively being implemented"
create_label "status:in-review"   "5319E7" "Implementation complete; PR open for review"
create_label "status:blocked"     "B60205" "Blocked on external dependency or human decision"
create_label "priority:high"      "D93F0B" "High priority task"
create_label "priority:medium"    "FBCA04" "Medium priority task"
create_label "priority:low"       "0E8A16" "Low priority task"
create_label "agent:antigravity"  "0052CC" "Locked by Antigravity agent"
create_label "agent:claude-code"  "D97706" "Locked by Claude Code agent"
create_label "agent:codex"        "10A37F" "Locked by OpenAI Codex agent"
create_label "agent:cursor"       "6B7280" "Locked by Cursor agent"

echo "[PASS] All 12 canonical AI workflow labels configured."
