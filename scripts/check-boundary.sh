#!/usr/bin/env bash
# Enforces declarative architectural boundary rules from .ai/boundary-rules.json.
# Usage: ./scripts/check-boundary.sh [project_root] [config_path]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${1:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
CONFIG_PATH="${2:-${PROJECT_ROOT}/.ai/boundary-rules.json}"

# Fail clearly if the boundary config file is missing.
if [[ ! -f "${CONFIG_PATH}" ]]; then
  echo "[FAIL] Boundary config not found: ${CONFIG_PATH}" >&2
  exit 1
fi

# Locate Python 3 for portable JSON parsing and regex evaluation across Linux/macOS/CI.
PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "[FAIL] python3 (or python) is required to run check-boundary.sh" >&2
  exit 1
fi

"${PYTHON_BIN}" - "${PROJECT_ROOT}" "${CONFIG_PATH}" <<'PY'
import json
import os
import re
import sys

project_root = os.path.abspath(sys.argv[1])
config_path = os.path.abspath(sys.argv[2])

with open(config_path, "r", encoding="utf-8") as fh:
    config = json.load(fh)

violations = []
total_files = 0

for boundary in config.get("boundaries", []):
    # Skip explicitly disabled boundary checks.
    if not boundary.get("enabled", True):
        continue

    name = boundary.get("name", "unnamed")
    allow_empty = bool(boundary.get("allowEmpty", False))
    extensions = {ext.lower() for ext in boundary.get("extensions", [])}
    matched_files = []

    # Collect matching files under each declared directory path.
    for rel_path in boundary.get("paths", []):
        full_dir = os.path.join(project_root, rel_path)
        if not os.path.isdir(full_dir):
            continue
        for root, _, files in os.walk(full_dir):
            for fname in files:
                ext = os.path.splitext(fname)[1].lower()
                if not extensions or ext in extensions:
                    matched_files.append(os.path.join(root, fname))

    # Guard against unconfigured or renamed directories unless allowEmpty is set.
    if not matched_files:
        if not allow_empty:
            violations.append(
                f"[{name}] No matching files found under configured paths: {', '.join(boundary.get('paths', []))}"
            )
        else:
            print(f"[INFO] Boundary '{name}': no source files present yet (allowEmpty=true).")
        continue

    # Compile boundary regex rules once before scanning files.
    compiled_rules = []
    for rule in boundary.get("forbiddenPatterns", []):
        flags = re.IGNORECASE if rule.get("caseInsensitive") else 0
        compiled_rules.append((re.compile(rule["pattern"], flags), rule["pattern"], rule["message"]))

    # Scan every matched file line-by-line for forbidden imports or includes.
    for file_path in sorted(matched_files):
        total_files += 1
        rel_file = os.path.relpath(file_path, project_root).replace("\\", "/")
        with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
            for line_num, line in enumerate(fh, start=1):
                for regex, raw_pattern, message in compiled_rules:
                    if regex.search(line):
                        violations.append(f"[{name}] {rel_file}:{line_num} — {message} (matched /{raw_pattern}/)")

if violations:
    print(f"[FAIL] Boundary isolation check failed with {len(violations)} violation(s):", file=sys.stderr)
    for item in violations:
        print(f"  - {item}", file=sys.stderr)
    sys.exit(1)

print(f"[PASS] Boundary isolation check passed ({total_files} file(s) scanned).")
PY
