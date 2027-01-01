# Lifecycle Hooks Guide

Antigravity supports optional lifecycle hooks via `.agents/hooks.json` (`SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`).

Hooks are **disabled by default** in `AI_Default` (shipped as `.agents/hooks.example.json`) so copying this template onto Windows, macOS, or Linux never breaks unexpectedly due to missing shells or interpreters.

---

## Enabling the Built-In Safety Gate

The bundled `PreToolUse` safety hook inspects `run_command` tool calls and blocks obvious high-risk patterns:
* Force-pushing to `main` or `master` (`git push --force` / `-f` targeting protected branches)
* Bypassing git hooks (`--no-verify`)
* Destructive workspace wipes (`rm -rf /`, `Remove-Item -Recurse -Force` on repo root or home dir)
* Direct `git reset --hard` (prompts the user with `"decision": "ask"` instead of running silently)

### Windows (PowerShell)
1. Copy `.agents/hooks.example.json` to `.agents/hooks.json`.
2. Set `"enabled": true`.
3. Verify the command points to `powershell -NoProfile -ExecutionPolicy Bypass -File ../scripts/hooks/pre-tool-safety.ps1` (relative to `.agents/`, which is the hook's working directory).

### macOS / Linux (Bash)
1. Copy `.agents/hooks.example.json` to `.agents/hooks.json`.
2. Set `"enabled": true`.
3. Change `command` to `bash ../scripts/hooks/pre-tool-safety.sh`.

---

## Contract Notes
* Hook scripts read camelCase JSON from **stdin** and must print valid protojson-compatible JSON to **stdout** (`{"decision": "allow"}`, `{"decision": "ask", "reason": "..."}`, or `{"decision": "deny", "reason": "..."}`).
* Keep hooks fast (< 1 second) because `PreToolUse` runs synchronously before matching tool calls.
* Test hooks locally by piping sample JSON into the script before enabling them.
