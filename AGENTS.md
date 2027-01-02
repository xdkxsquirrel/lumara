# AGENTS.md — Autonomous AI Engineering & Repository Protocol

This file is the single source of truth governing all AI coding agents (Antigravity, Claude Code, Codex, Cursor, and sub-agents) operating in this repository. Follow every rule strictly.

> **Product context:** `README.md` is the product specification and `MILESTONES.md` is the ordered list of epics.

---

## 1. Repository Layout & State Files

* `AGENTS.md` — System rules, project commands, and agent workflow protocol (`CLAUDE.md` imports `@AGENTS.md` for Claude Code so both stay in sync).
* `README.md` — Product specification, working rules, architecture blueprint, and packaging overview.
* `MILESTONES.md` — Ordered milestones with epic slugs, scope, dependencies, and exit checks. Plan one milestone at a time.
* **Work Backlog** (configured in Section 2 as `github` or `local`):
  * **GitHub Mode (recommended for hosted repos):** GitHub Issues labeled `agent-task`, managed via `gh issue` and formatted using `.github/ISSUE_TEMPLATE/agent-task.md`.
  * **Local Mode (for offline or prototype repos):** Markdown task files in `tasks/` (`001-short-slug.md`) formatted using `tasks/_TEMPLATE.md`.
* `PROGRESS.md` — Append-only architectural, public-interface, and build-convention log read by downstream tasks.
* `docs/memory/INDEX.md` — Curated, repo-tracked index of atomic project knowledge notes (binding domain rules, dev environment traps, calibration baselines, external data quirks, and failed approaches).
* `docs/adr/` — Architecture Decision Records explaining *why* major technical choices were made.
* `.ai/boundary-rules.json` — Declarative architectural boundary rules enforced by `scripts/check-boundary.{ps1,sh}`.
* `.agents/skills/` — On-demand procedural runbooks (`bootstrap-project`, `plan-epic`, `execute-task`, `code-review`, `record-memory`, `debug-and-calibrate`).

### Issue / Task Label Taxonomy (GitHub Mode)
* **Type:** `agent-task` (required on all agent-executable issues).
* **Workflow Status (mutually exclusive while open):**
  * `status:todo` — Queued work item not yet started.
  * `status:in-progress` — Locked and actively being implemented by an agent.
  * `status:in-review` — Implementation complete; Pull Request open awaiting human review/merge.
  * `status:blocked` — Blocked on an external dependency, missing specification, or human decision.
  * *(When a Pull Request merges and closes the issue, GitHub's `CLOSED` state is the authoritative `done` signal for downstream `depends_on` checks.)*
* **Priority:** `priority:high` | `priority:medium` | `priority:low`
* **Agent Lock:** `agent:antigravity` | `agent:claude-code` | `agent:codex` | `agent:cursor`
* **Epic (optional):** `epic:<slug>` (use the exact slugs in `MILESTONES.md`, e.g., `epic:project-scaffold`)

*(In Local Mode, mirror `status`, `priority`, `depends_on`, `assigned_agent`, and `epic` in the task file's YAML frontmatter.)*

---

## 2. Project Profile & Verification Commands

Values for this repository (`docs/LANGUAGE_PRESETS.md` holds the generic presets they were based on):

* **Project Name:** `Lumara`
* **Repository / Remote:** `xdkxsquirrel/lumara` *(public repository: never commit customer data)*
* **Backlog Mode:** `github`
* **Default Branch:** `main`
* **Primary Stack:** Python 3.11+, Tkinter / `ttk`, SQLAlchemy Core on SQLite (PostgreSQL later), PyInstaller
* **Core Domain Path:** `src/lumara/engine` *(framework-free rules, services, models, and ports)*
* **Thin Shell / Adapter Path:** `src/lumara/adapters` *(database, files, mail, SMS, PDF)*, `src/lumara/ui` *(Tkinter)*, and `src/lumara/app.py` *(composition root)*
* **Strict / Safety-Critical Profile:** `disabled` *(Section 5.4 applies instead)*

### Standard Commands
* **Install / Configure:** `python -m venv .venv` then `.venv\Scripts\python.exe -m pip install -e ".[dev]"`
* **Build:** `.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/lumara.spec`
* **Unit Test (Single):** `.venv\Scripts\python.exe -m pytest tests/<test_file>.py -v`
* **Full Test Suite:** `.venv\Scripts\python.exe -m pytest -v`
* **Lint / Format Check:** `.venv\Scripts\python.exe -m ruff check src tests` and `.venv\Scripts\python.exe -m ruff format --check src tests`
* **Type Check / Static Analysis:** `.venv\Scripts\python.exe -m mypy src`
* **Run From Source:** `.venv\Scripts\python.exe -m lumara`
* **Smoke Test Standalone `.exe`:** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/smoke-exe.ps1` *(after the build; never call the `.exe` directly, because PowerShell does not wait for it; add `-HidePython` to prove that the program needs no Python)*
* **Check Standalone `.exe` Like a User:** `.venv\Scripts\python.exe -m pytest tests/exe_checks.py -v` *(after the build; not part of the full test suite)*
* **Boundary Isolation Check:** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-boundary.ps1` *(or `./scripts/check-boundary.sh`)*
* **Workflow Health Check:** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-workflow-health.ps1` *(or `./scripts/check-workflow-health.sh`)*

### Tooling & Shell Portability Notes
* **GitHub CLI Auth (GitHub Mode):** Authenticate `gh` with a repo-scoped fine-grained PAT in `GH_TOKEN` (minimum permissions: `Metadata: Read-only`, `Issues: Read and write`, `Pull requests: Read and write`; add `Contents: Read and write` if pushing via token). Never commit tokens to the repo.
* **Windows PowerShell 5.1:** Do not chain commands with `&&` or `||`; run commands sequentially (or separated by `;`) and verify `$LASTEXITCODE -eq 0` after each native command. When launching scripts with env overrides, use PowerShell `$env:VAR='...'` rather than `cmd /c set` to avoid quoting bugs, and pass UTF-8 flags (e.g., `python -X utf8`) when needed.

---

## 3. Operating Modes

### 3.1 Planner Mode: Decomposing Work
When asked to plan an epic, feature, or roadmap, **do not write implementation code**. Decompose the work into atomic tasks (GitHub Issues via `gh issue create` in GitHub Mode, or sequential `tasks/NNN-slug.md` files in Local Mode). See `.agents/skills/plan-epic/SKILL.md` for the full runbook.

1. **Canonical Schema:** Use `.github/ISSUE_TEMPLATE/agent-task.md` (or `tasks/_TEMPLATE.md`), including `## Task Metadata` YAML (`priority`, `depends_on`, `verify_cmd`, `context_files`), `## Dependencies`, `## User Story`, `## Technical Specification`, and `## Acceptance Criteria`.
2. **Atomicity Rule:** Every task must fit cleanly in a single agent session (~1–3 files modified, ~150–300 lines changed max, excluding generated fixtures/tests). Split anything larger.
3. **Topological Dependencies:** Create prerequisite tasks first so exact IDs exist before dependent tasks reference them in `depends_on`. Never create circular dependencies.
4. **Automated Verification Only:** Every task MUST define a concrete `verify_cmd` that exits `0` only when the behavior works (and includes linting/static analysis and boundary checks when touching core modules). Never specify "manual inspection" as the sole verification.
5. **Human Review Gate:** Present created task IDs, titles, links, and dependency order to the user and **stop for approval** before starting implementation.

### 3.2 Worker Mode: Executing a Single Task
When invoked to execute backlog work (or a specific task `#N`), process **strictly ONE task per session** to keep context clean and reviews atomic. See `.agents/skills/execute-task/SKILL.md` for the full runbook.

#### Step 0: Orient
1. Read `PROGRESS.md` to understand current architecture, public interfaces, and build conventions.
2. Read `docs/memory/INDEX.md` and open any memory notes relevant to the domain, data sources, or dev environment.
3. Check `docs/adr/` if the task touches core architecture.

#### Step 1: Select & Lock
1. Sync the default branch cleanly (`git checkout <default>` and `git pull --ff-only` when a remote exists; never discard uncommitted user work).
2. Find the lowest-numbered `status:todo` task (or the requested `#N`) whose `depends_on` items are **all** complete (`CLOSED` in GitHub Mode, `status: done` in Local Mode).
   * If none qualify, report `NO_READY_TASKS` and stop.
3. Lock the task immediately before editing code:
   * **GitHub Mode:** `gh issue edit <N> --remove-label "status:todo" --add-label "status:in-progress" --add-label "agent:<agent>"`
   * **Local Mode:** Set `status: in-progress` and `assigned_agent: "<agent>"` in the task frontmatter.
4. Create an isolated branch from the default branch: `git checkout -b <type>/issue-<N>-<slug>` (e.g., `feat/issue-12-add-parser`, `fix/issue-15-null-guard`).

#### Step 2: Implement & Verify
1. Implement strictly within the task's Technical Specification and Sections 4–5 of this file. Avoid unrequested refactors outside scope.
2. Write or extend automated tests covering happy paths, edge cases, exact boundary thresholds, golden reference outputs, and invalid/missing-input fail-closed behavior.
3. Run every command in `verify_cmd`, the full test suite, linter/static analysis, and the boundary isolation check. Confirm exit code `0` with zero new warnings.

#### Step 3: Self-Review & Knowledge Capture
1. Review your own `git diff` against the spec, security rules, and documentation standards (see `.agents/skills/code-review/SKILL.md`).
2. If you discovered a non-obvious environment trap, external API/data quirk, calibration finding, or dead-end approach, capture an atomic note in `docs/memory/` and add it to `docs/memory/INDEX.md` (see `.agents/skills/record-memory/SKILL.md`).
3. If the task introduces a lasting architectural decision, add a short ADR in `docs/adr/`.

#### Step 4: Document, Push & Open PR
1. Append a concise entry for `#N` to `PROGRESS.md` (date, summary of changes, new public interfaces / build targets / commands).
2. Commit with a conventional commit message referencing the task: `<type>(<scope>): <concise summary> (#<N>)`.
3. **GitHub Mode:**
   * Push the branch (`git push -u origin <branch>`) and open a Pull Request targeting the default branch using `.github/PULL_REQUEST_TEMPLATE.md` with `Closes #<N>` in the body.
   * Post an **Execution Log** comment on Issue `#N` recording: UTC timestamp, agent name, branch, commit SHA, PR URL, and exact verification commands + pass counts.
   * Update labels: `gh issue edit <N> --remove-label "status:in-progress" --add-label "status:in-review"`.
   * Stop and report the PR URL to the user. **Never push directly to the default branch or self-merge without explicit user instruction.**
4. **Local Mode:**
   * Append the Execution Log to the task's `## Execution Log` section, set `status: in-review` (or `done` once verified and merged by the user), commit on the feature branch, and report the branch & verification summary to the user.

### 3.3 Review / Audit Mode
When asked to review a PR, branch, or module, do not rubber-stamp. Inspect the diff, run tests independently, verify spec conformance, boundary isolation, security/secret hygiene, error handling, and test quality, and report findings ordered by severity (**Blocking**, **Important**, **Suggestion**). See `.agents/skills/code-review/SKILL.md`.

### 3.4 Blockers & Session Handoff
* **Blocker:** If blocked by missing requirements, failing external dependencies, or an architectural conflict, document the exact blocker, evidence, and options on the issue/task, switch `status:in-progress` to `status:blocked`, and report to the user.
* **Session Handoff:** If work must pause mid-task (e.g., context limit or awaiting user input), produce a concise handoff summary using `docs/HANDOFF_TEMPLATE.md` (current branch, completed steps, failing command/test, exact next step).

---

## 4. Architecture, Testing & Safety Guardrails

### 4.1 Boundary Isolation (Pure Core vs. Thin Shell)
* **Core Domain (`src/lumara/engine`):** Pure business rules, simulation, calculations, domain models, and state machines. Must remain completely independent of UI frameworks, web frameworks, OS/windowing/graphics libraries, and direct external I/O drivers.
* **Thin Shell / Adapters (`src/lumara/adapters`, `src/lumara/ui`, `src/lumara/app.py`):** Translates external inputs (HTTP, CLI, GUI events, files, network) into explicit core data contracts, calls the core, and renders or persists core outputs. Keep business rules out of the shell.
* **Enforcement:** Encode forbidden imports/includes in `.ai/boundary-rules.json` and run `scripts/check-boundary.{ps1,sh}` in every verification pass and CI run.

### 4.2 Binding Domain Rules & Fail-Closed Behavior
* Record non-negotiable user or domain constraints in `docs/memory/domain-rules.md`.
* Missing, stale, or ambiguous evidence must **fail closed** (return an explicit `UNVERIFIED` / error state) rather than silently defaulting to `PASS` or hiding a failure.
* Version cached extractions/derivations (`EXTRACT_VERSION` / `ENGINE_VERSION` or schema version) so logic improvements cleanly invalidate stale cached results.

### 4.3 Testing, Golden Answers & Calibration
* **Pin Known Answers & Boundaries:** Test exact threshold boundaries (including unrounded comparisons), deterministic worked examples, and invalid/missing-input cases.
* **Offline Corpus Replay (Heuristics / Parsers / Classifiers):** Never tune pattern matching, scoring, or detectors on 2–3 anecdotes alone. Cache a representative corpus offline, replay the detector across the whole corpus, inspect every changed verdict before shipping, and document failed pattern ideas in `docs/memory/`.
* **Real State Verification (UI / Integration):** Verify computed rendered behavior (e.g., computed visibility styles, actual DOM/API payloads, cache/reload behavior) rather than fragile proxies.
* **Test Integrity:** Never delete, skip, mock away, or loosen assertions on failing tests just to make a run pass. Fix the root cause or escalate if the specification changed.

### 4.4 Environment, Data & Security Hygiene
* **Isolate Dev & Test Runs:** Never send test traffic to a user's running local server, write into the user's live data directory, or expose real personal credentials/emails during tests. Use dedicated test ports, temporary/scratch data directories, and placeholder identities.
* **Secrets & PII:** Never commit `.env` files, API keys, tokens, private keys, or personal contact data. Audit `git diff --cached` before committing.
* **Safe Git & Shell Practices:** Never run destructive git commands (`git push --force` to shared branches, `git reset --hard` over uncommitted work, `--no-verify`) or add unrequested third-party dependencies without explicit justification.

---

## 5. Language-Agnostic Engineering & Documentation Standards

### 5.1 Baseline Code Quality (All Languages)
1. **Explicit Types & Safe Conversions:** Prefer strong/explicit typing and explicit conversions over implicit narrowing, silent coercion, or untyped dicts/blobs at module boundaries.
2. **Initialize Everything:** Give every variable, struct field, and state object an explicit, valid initial value at declaration.
3. **Explicit Error Handling:** Never swallow errors or exceptions silently. Return structured error values/results or raise typed domain errors with actionable context.
4. **Exhaustive State & Variant Handling:** Handle every enum/union/state case explicitly so newly added states fail loudly at compile time or test time instead of falling silently into a catch-all.
5. **Small, Readable Functions:** Favor guard clauses, clear exit paths, immutability by default, and focused functions (hard cap 35 lines, see Section 5.4).
6. **Zero-Warning Gate:** All modified code must compile/type-check cleanly and pass the project's formatter and linter with zero warnings.

### 5.2 Optional Strict / Safety-Critical Core Profile
*(Enable in Section 2 for real-time, embedded, game-simulation, or MISRA-like core modules.)*
1. **Deterministic & Bounded Resources:** No unbounded dynamic heap allocation after initialization; prefer fixed-capacity buffers, arenas, or caller-owned output buffers.
2. **No Exceptions / No RTTI (where applicable):** Return explicit status/error enums or `Optional`/`Result` types.
3. **Bounded Control Flow:** No `goto`, no unbounded recursion, explicit loop upper bounds, and exhaustive switches without hiding missing enum values behind `default:`.
4. **Strict Static Analysis Gate:** Every task touching the strict core MUST pass the configured static analyzer (e.g., `clang-tidy`, `clippy -D warnings`) with warnings treated as errors.

### 5.3 Documentation & Commenting Standards
1. **Function & Type Docstrings:** Every public and internal function, method, class/struct/enum/interface, and non-trivial test helper MUST include a docstring in the language's idiomatic format (Doxygen, Google/NumPy Python docstrings, JSDoc/TSDoc, Rustdoc, Go doc, XML docs) describing its purpose, parameters, return value, and error conditions.
2. **Constant Number Rationales:** Every non-obvious constant, numeric default, threshold, tolerance, timeout, capacity, or scaling factor MUST have a comment explaining **why** that exact number was chosen.
3. **Control-Flow & Block Comments:** Place a concise comment directly above non-trivial conditionals, guard clauses, loops, switches, and logical blocks explaining **what** it guards or accomplishes and **why** (avoid restating trivial syntax).

### 5.4 Lumara Python Profile (Mandatory)
1. **Size limits:** Functions and methods ≤ 35 lines of code (excluding docstrings and blank lines), cyclomatic complexity ≤ 8, ≤ 5 parameters, ≤ 3 nesting levels, modules ≤ 350 lines. Enforced by Ruff and `tests/test_architecture_guardrails.py`.
2. **Typing and models:** `from __future__ import annotations` in every module, strict `mypy`, `@dataclass(frozen=True)` records, `Enum` states, and `typing.Protocol` ports.
3. **Layering:** `ui/` calls `engine/` services only. Only `app.py` imports `adapters/`. SQL, file, network, and PDF libraries stay in `adapters/`.
4. **Portable persistence:** Every table uses UUID text keys, UTC timestamps, and a `row_version`. SQLite-only features stay behind a port so PostgreSQL can replace them.
5. **Industry-neutral engine:** Tax or other industry terms belong in industry pack data, never in `engine/` code.
6. **Tkinter threading:** Create and change widgets on the main thread only. Background work returns results through `queue.Queue` and `root.after(...)`.
7. **Frozen paths:** Read bundled assets from `sys._MEIPASS`. Write only to the user data directory.
8. **Outbound safety:** Development and tests use Dry-Run mode and placeholder contacts. Never send a real email or SMS from a test.
