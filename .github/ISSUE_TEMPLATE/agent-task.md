---
name: Agent Task
about: Atomic, machine-parseable engineering task governed by AGENTS.md
title: ""
labels: ["agent-task", "status:todo"]
assignees: ""
---

## Task Metadata
```yaml
priority: high # high | medium | low
depends_on: [] # e.g., [1, 2] (exact GitHub Issue numbers)
verify_cmd: "<exact command(s) that exit 0 on pass; include tests, linter, and boundary check>"
context_files:
  - "AGENTS.md"
  - "PROGRESS.md"
  - "docs/memory/INDEX.md"
```

## Dependencies
<!-- List exact issue links (e.g., - #1) or "None" -->
None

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
- [ ] `PROGRESS.md` updated with new interfaces/changes (and `docs/memory/` if any pitfalls or quirks were discovered)
