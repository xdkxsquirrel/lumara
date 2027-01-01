---
name: Agent Bug Report
about: Reproducible defect formatted for autonomous investigation and regression testing
title: "fix(<scope>): "
labels: ["agent-task", "status:todo", "priority:high"]
assignees: ""
---

## Task Metadata
```yaml
priority: high # high | medium | low
depends_on: [] # Prerequisite issue numbers, if any
verify_cmd: "<regression test command + full suite + linter>"
context_files:
  - "AGENTS.md"
  - "PROGRESS.md"
  - "docs/memory/INDEX.md"
```

## Dependencies
None

## Reproduction Steps
1. Exact command, input payload, or UI state required to trigger the bug:
   ```text
   <command or input>
   ```
2. Observed behavior (exact error message, exit code, or wrong value):
   * ...
3. Expected behavior (exact golden output, status code, or invariant):
   * ...

## Scope & Constraints
* Suspected module(s) or boundary:
* Binding domain rules or invariants that must hold:

## Acceptance Criteria
- [ ] A failing automated regression test reproduces the bug before the fix is applied
- [ ] Fix resolves the root cause without breaking existing tests or architectural boundaries
- [ ] Full test suite, linter/static analysis, and boundary check exit `0` with zero warnings
- [ ] If caused by a non-obvious environment trap or external data quirk, documented in `docs/memory/`
