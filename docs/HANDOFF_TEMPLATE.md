# Session Handoff — Issue #<N>

Use this template whenever work must pause mid-task (context limit, blocker, or awaiting user decision) so the next session resumes cleanly with zero lost context.

* **Timestamp (UTC):** YYYY-MM-DDTHH:MM:SSZ
* **Agent:** `<antigravity | claude-code | codex | cursor>`
* **Task / Issue:** `#<N>` — `<title>`
* **Branch:** `<branch-name>`
* **Working Tree Status:** `clean` | `uncommitted changes in: <files>`

## Completed So Far
* Concrete file changes and passing checks already completed.

## Current State / Blocker
* Exact command run and failing output (or exact ambiguity requiring a human decision):
  ```text
  <command + error output>
  ```

## Next Exact Step
1. Single concrete action the next session should take first.
2. Verification command(s) remaining before PR creation.

## Key Context Files
* `<path/to/file>`
