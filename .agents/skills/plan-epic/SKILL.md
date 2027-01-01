---
name: plan-epic
description: >-
  Decompose an epic, feature, milestone, or roadmap into atomic, dependency-ordered
  agent tasks (GitHub Issues or local tasks/*.md) without writing implementation code.
  Use when the user asks to plan a feature, break down an epic, or create backlog tasks.
---

# Plan Epic Skill (Planner Mode)

Follow `AGENTS.md` Section 3.1 strictly. **Never write implementation code in Planner Mode.**

## Steps

1. **Orient Before Planning**
   * Read `AGENTS.md`, `PROGRESS.md`, `docs/memory/INDEX.md` (plus relevant notes, especially `domain-rules.md`), and relevant `docs/adr/` entries.
   * Inspect existing interfaces and directory layout so every task specifies exact file paths, signatures, and contracts.
   * Check existing backlog items (`gh issue list --state open --label "agent-task"` or `tasks/*.md`) to avoid duplicating work and to know existing IDs.

2. **Design an Acyclic, Atomic Task Graph**
   * Split the epic into vertical or clean foundational slices where each task:
     * Modifies roughly **1–3 files** (~150–300 LOC max, excluding fixtures/tests).
     * Has a clear single responsibility and unambiguous Technical Specification.
     * Preserves Core Domain vs. Thin Shell boundary isolation (build core contracts & pure logic first, wire shell/UI/CLI adapters in downstream tasks).
     * Has a concrete, deterministic `verify_cmd` that exits `0` only when acceptance criteria pass (never "manual inspection").
     * Lists exact `context_files` the Worker will need.
   * Verify the dependency graph (`depends_on`) is a DAG with zero cycles.

3. **Create Tasks in Topological Order**
   * Create prerequisite tasks first so exact IDs exist before creating dependent tasks.
   * **GitHub Mode:**
     * Format each issue body using `.github/ISSUE_TEMPLATE/agent-task.md`.
     * Create via `gh issue create --title "<concise title>" --label "agent-task,status:todo,priority:<high|medium|low>,epic:<slug>" --body-file <temp_body_file>` (using a temp file avoids shell escaping glitches on Windows PowerShell and Bash).
     * Include exact `depends_on: [1, 2]` in `## Task Metadata` AND clickable `- #1` links under `## Dependencies`.
   * **Local Mode:**
     * Find the highest numeric prefix in `tasks/` and increment sequentially (`001-slug.md`, `002-slug.md`, ...).
     * Format each file using `tasks/_TEMPLATE.md` with exact `depends_on: ["001"]`.

4. **Human Review Gate (Mandatory Stop)**
   * Present a concise summary table to the user:
     * Task ID / Issue link
     * Title & Priority
     * `depends_on`
     * Exact `verify_cmd`
   * Highlight any open design questions or assumptions.
   * **Stop and wait for explicit human approval** before executing any task.
