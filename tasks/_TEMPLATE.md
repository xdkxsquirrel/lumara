---
id: "001"
title: "Short descriptive title"
status: todo # todo | in-progress | in-review | done | blocked
priority: high # high | medium | low
epic: "" # optional slug, e.g., core-engine
depends_on: [] # e.g., ["001", "002"]
assigned_agent: "" # antigravity | claude-code | codex | cursor
verify_cmd: "<exact shell command that exits 0 on pass; include tests, linter, and boundary check>"
context_files:
  - "AGENTS.md"
  - "PROGRESS.md"
  - "docs/memory/INDEX.md"
completed_at: ""
---

## User Story
As a <role>, I want <capability> so that <outcome>.

## Technical Specification
* Concrete implementation details, public interfaces/signatures, data contracts, or file paths.
* Edge cases, boundary thresholds, and fail-closed error behavior to handle.
* Out-of-scope items explicitly excluded to keep this task atomic.

## Acceptance Criteria
- [ ] Criterion 1 (mapped to automated unit/integration test)
- [ ] Criterion 2 (mapped to automated boundary/edge-case test)
- [ ] Full test suite, linter/static analysis, and boundary isolation checks exit `0` with zero warnings
- [ ] `PROGRESS.md` updated with new interfaces/changes

## Execution Log
<!-- Agents append UTC timestamp, agent name, branch, commit SHA, and verification output below -->
