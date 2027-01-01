#!/usr/bin/env bash
# Validates AI workflow repository files, JSON configs, skill frontmatter, and rule budgets.
# Usage: ./scripts/check-workflow-health.sh [--strict] [project_root]

set -euo pipefail

STRICT="0"
PROJECT_ROOT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --strict)
      STRICT="1"
      shift
      ;;
    *)
      PROJECT_ROOT="$1"
      shift
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -z "${PROJECT_ROOT}" ]]; then
  PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
fi

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "[FAIL] python3 (or python) is required to run check-workflow-health.sh" >&2
  exit 1
fi

"${PYTHON_BIN}" - "${PROJECT_ROOT}" "${STRICT}" <<'PY'
import json
import os
import re
import sys

# Antigravity truncates single rule files beyond 24,000 bytes; keep AGENTS.md under this cap.
MAX_RULE_FILE_BYTES = 24000

project_root = os.path.abspath(sys.argv[1])
strict = sys.argv[2] == "1"

errors = []
warnings = []

required_files = [
    "AGENTS.md",
    "CLAUDE.md",
    "PROGRESS.md",
    ".ai/boundary-rules.json",
    ".github/ISSUE_TEMPLATE/agent-task.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "tasks/_TEMPLATE.md",
    "docs/memory/INDEX.md",
    "docs/memory/_TEMPLATE.md",
    "docs/adr/0000-template.md",
    "docs/HANDOFF_TEMPLATE.md",
]

# 1. Confirm all canonical workflow state files and templates exist.
for rel in required_files:
    if not os.path.isfile(os.path.join(project_root, rel)):
        errors.append(f"Missing required workflow file: {rel}")

# 2. Verify CLAUDE.md delegates cleanly to AGENTS.md without drift.
claude_path = os.path.join(project_root, "CLAUDE.md")
if os.path.isfile(claude_path):
    with open(claude_path, "r", encoding="utf-8") as fh:
        claude_text = fh.read().strip()
    if not re.search(r"^@AGENTS\.md$", claude_text, re.MULTILINE):
        errors.append("CLAUDE.md must import @AGENTS.md to prevent rule drift.")

# 3. Verify AGENTS.md stays within the 24,000-byte per-file rule cap.
agents_path = os.path.join(project_root, "AGENTS.md")
if os.path.isfile(agents_path):
    size = os.path.getsize(agents_path)
    if size > MAX_RULE_FILE_BYTES:
        errors.append(
            f"AGENTS.md is {size} bytes, exceeding the {MAX_RULE_FILE_BYTES}-byte rule limit. "
            "Move bulky details into .agents/skills/ or docs/."
        )
    else:
        print(f"[INFO] AGENTS.md size: {size} / {MAX_RULE_FILE_BYTES} bytes.")

# 4. Validate JSON configuration files parse cleanly.
for rel in [
    ".ai/boundary-rules.json",
    ".agents/hooks.example.json",
    ".agents/hooks.json",
    ".claude/launch.example.json",
]:
    full = os.path.join(project_root, rel)
    if os.path.isfile(full):
        try:
            with open(full, "r", encoding="utf-8") as fh:
                json.load(fh)
        except Exception as exc:
            errors.append(f"Invalid JSON in {rel}: {exc}")

# 5. Validate every SKILL.md under .agents/skills/ has valid YAML frontmatter.
skills_root = os.path.join(project_root, ".agents", "skills")
if os.path.isdir(skills_root):
    for root, _, files in os.walk(skills_root):
        for fname in files:
            if fname != "SKILL.md":
                continue
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, project_root).replace("\\", "/")
            with open(full, "r", encoding="utf-8") as fh:
                content = fh.read()
            fm_match = re.match(r"^---\r?\n(.*?)\r?\n---", content, re.DOTALL)
            if not fm_match:
                errors.append(f"Skill missing YAML frontmatter block: {rel}")
                continue
            fm = fm_match.group(1)
            if not re.search(r"^name:\s*[a-z0-9][a-z0-9-]*\s*$", fm, re.MULTILINE):
                errors.append(f"Skill frontmatter missing lowercase hyphenated 'name': {rel}")
            if not re.search(r"^description:\s*\S+", fm, re.MULTILINE):
                errors.append(f"Skill frontmatter missing 'description': {rel}")

# 6. Verify every local markdown link inside docs/memory/INDEX.md resolves.
memory_index = os.path.join(project_root, "docs", "memory", "INDEX.md")
if os.path.isfile(memory_index):
    memory_dir = os.path.dirname(memory_index)
    with open(memory_index, "r", encoding="utf-8") as fh:
        raw = fh.read()
    cleaned = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    for target in re.findall(r"\[[^\]]+\]\(([^)]+\.md)\)", cleaned):
        if target.startswith(("http://", "https://")):
            continue
        if not os.path.isfile(os.path.join(memory_dir, target)):
            errors.append(f"Broken link in docs/memory/INDEX.md: {target}")

# 7. Check for unreplaced {{PLACEHOLDER}} tokens in AGENTS.md and PROGRESS.md.
for rel in ["AGENTS.md", "PROGRESS.md"]:
    full = os.path.join(project_root, rel)
    if os.path.isfile(full):
        with open(full, "r", encoding="utf-8") as fh:
            text = fh.read()
        tokens = sorted(
            {
                m.group(0)
                for m in re.finditer(r"\{\{[^{}]+\}\}", text)
                if m.group(0) not in {"{{PLACEHOLDER}}", "{{...}}"}
            }
        )
        if tokens:
            msg = f"Unreplaced template placeholders in {rel}: {', '.join(tokens)}"
            if strict:
                errors.append(msg)
            else:
                warnings.append(f"{msg} (run with --strict after bootstrapping a real project)")

for w in warnings:
    print(f"[WARN] {w}")

if errors:
    print(f"[FAIL] Workflow health check failed with {len(errors)} error(s):", file=sys.stderr)
    for e in errors:
        print(f"  - {e}", file=sys.stderr)
    sys.exit(1)

print("[PASS] Workflow health check passed.")
PY
