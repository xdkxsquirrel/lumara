#!/usr/bin/env bash
# Sample Antigravity PreToolUse safety hook blocking high-risk shell commands.
# Reads camelCase PreToolUse JSON from stdin and emits a strict protojson decision on stdout.

set -euo pipefail

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  # Fail open cleanly if Python is unavailable.
  printf '{"decision":"allow"}\n'
  exit 0
fi

# Pass script via -c (not a heredoc) so sys.stdin preserves the hook's piped JSON payload.
"${PYTHON_BIN}" -c '
import json
import re
import sys

raw = sys.stdin.read()
if not raw.strip():
    print(json.dumps({"decision": "allow"}))
    sys.exit(0)

try:
    payload = json.loads(raw)
except Exception:
    print(json.dumps({"decision": "allow"}))
    sys.exit(0)

cmd = str(payload.get("toolCall", {}).get("args", {}).get("CommandLine", ""))

# Hard-deny force pushes targeting default branches.
if re.search(r"\bgit\s+push\b.*(--force\b|-f\b|--force-with-lease\b).*\b(main|master)\b", cmd, re.I) or re.search(
    r"\bgit\s+push\b.*\b(main|master)\b.*(--force\b|-f\b|--force-with-lease\b)", cmd, re.I
):
    print(json.dumps({"decision": "deny", "reason": "Force-pushing to main/master is forbidden by AGENTS.md Section 4.4."}))
    sys.exit(0)

# Hard-deny bypassing git hooks via --no-verify.
if re.search(r"\bgit\s+(commit|push)\b.*--no-verify\b", cmd, re.I):
    print(json.dumps({"decision": "deny", "reason": "Bypassing git hooks with --no-verify is forbidden by AGENTS.md Section 4.4."}))
    sys.exit(0)

# Hard-deny catastrophic root or home directory wipes.
if re.search(r"\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+(/|~|\$HOME)(\s|$)", cmd, re.I):
    print(json.dumps({"decision": "deny", "reason": "Catastrophic recursive delete blocked by safety-gate hook."}))
    sys.exit(0)

# Require explicit user confirmation for destructive working-tree resets or cleans.
if re.search(r"\bgit\s+reset\s+--hard\b", cmd, re.I) or re.search(r"\bgit\s+clean\s+-[a-z]*f", cmd, re.I):
    print(json.dumps({"decision": "ask", "reason": "Destructive working-tree command requires explicit user confirmation."}))
    sys.exit(0)

print(json.dumps({"decision": "allow"}))
'
