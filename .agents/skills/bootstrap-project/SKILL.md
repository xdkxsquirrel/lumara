---
name: bootstrap-project
description: >-
  Configure the AI_Default workflow template for a new or existing repository.
  Use when adopting this workflow in a project, replacing AGENTS.md placeholders,
  configuring language toolchains, setting up boundary rules, or initializing GitHub labels.
---

# Bootstrap Project Skill

Configure `AGENTS.md`, `PROGRESS.md`, `.ai/boundary-rules.json`, `docs/memory/`, and CI for the active repository without leaving template placeholders behind.

## Steps

1. **Inspect the Repository**
   * Detect existing language(s), build system, package manager, test runner, formatter, linter, static analyzer, directory structure, and git remote (`git remote -v`).
   * Consult `docs/LANGUAGE_PRESETS.md` for standard commands matching the detected stack.
   * Confirm with the user (if not already clear) on:
     * Backlog mode: `github` (GitHub Issues + PRs) vs. `local` (`tasks/*.md`).
     * Core domain path vs. thin shell/adapter path for boundary isolation.
     * Whether the optional Strict / Safety-Critical profile (Section 5.2) applies.

2. **Populate Core State Files**
   * Update Section 2 of `AGENTS.md` with exact project metadata and verified build, test, lint, static-analysis, and boundary-check commands (remove all `{{...}}` placeholders).
   * Update `PROGRESS.md` Architecture Overview and Build & Verification Conventions to match `AGENTS.md`, and set today's date on `Task 000`.
   * Ensure `CLAUDE.md` contains `@AGENTS.md`.

3. **Configure Boundary Isolation & Environment Hygiene**
   * Edit `.ai/boundary-rules.json` to declare the core domain directory (e.g., `src/core`, `valuation/engine`, `src/game_core`), file extensions, and forbidden framework/UI/OS import or include regexes.
   * Seed `docs/memory/domain-rules.md` with any known binding business/domain invariants.
   * Seed `docs/memory/dev-environment.md` with test-port isolation, scratch data directory variables, placeholder credentials, and OS/shell gotchas.
   * If using Claude Code local dev launch, copy `.claude/launch.example.json` to `.claude/launch.json` (gitignored) with isolated env overrides.

4. **Configure Backlog & CI**
   * **GitHub Mode:** Run `scripts/setup-github-labels.ps1` (Windows) or `./scripts/setup-github-labels.sh` (Unix) once `gh` is authenticated; uncomment and tailor the stack job in `.github/workflows/ci.yml`.
   * **Local Mode:** Keep `tasks/_TEMPLATE.md` and remove unused GitHub-only steps if desired, or leave `.github/` ready for future hosting.
   * Optional: if the user wants PreToolUse safety hooks enabled, follow `docs/HOOKS.md` to copy `.agents/hooks.example.json` to `.agents/hooks.json`.

5. **Verify Setup**
   * Run every configured command in `AGENTS.md` Section 2 (build, test, lint, boundary check).
   * Run the strict workflow health check:
     * Windows: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-workflow-health.ps1 -Strict`
     * Unix: `./scripts/check-workflow-health.sh --strict`
   * Confirm zero remaining `{{...}}` placeholders and exit code `0`.
