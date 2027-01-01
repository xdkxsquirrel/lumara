# PROGRESS.md — Architectural & Interface Log

Append-only log of completed tasks, architectural decisions, public interfaces, and build/verification conventions for downstream agents and contributors.

> **How to use:** Read this file at the start of every session before editing code. At the end of every completed task, append one concise entry under **Task Log** — never rewrite historical entries except to correct factual errors.

---

## Architecture Overview

* **Status:** Specification stage. No application code exists yet. The layout below is the target for Milestone 1.
* **Core Domain (`src/lumara/engine`):** Customer, case, document, questionnaire, and notification rules plus the `Protocol` ports they depend on. No GUI, SQL, network, or PDF imports.
* **Adapters (`src/lumara/adapters`):** Implementations of engine ports: database, file vault, mail, SMS, PDF, and credential storage.
* **Desktop UI (`src/lumara/ui`):** Tkinter / `ttk` views that call engine services through a background worker.
* **Composition Root (`src/lumara/app.py`):** Resolves paths, wires adapters into services, and handles `--headless-smoke`.
* **Tests (`tests`):** Automated unit, boundary, golden-answer, and architectural isolation suites.

## Build & Verification Conventions

* Install / Configure: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`
* Build: `.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/lumara.spec`
* Test: `.venv\Scripts\python.exe -m pytest -v`
* Lint / Static Analysis: `.venv\Scripts\python.exe -m ruff check src tests`, `.venv\Scripts\python.exe -m ruff format --check src tests`, `.venv\Scripts\python.exe -m mypy src`
* Boundary Check: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-boundary.ps1` (or `./scripts/check-boundary.sh`)

---

## Task Log

<!--
### Issue #<N> — <Short descriptive title>
* **Date:** YYYY-MM-DD
* **Changes:**
  * Concise bullet summarizing files added/modified and behavior implemented.
  * Concise bullet summarizing tests and edge cases verified.
* **Public Interfaces / Targets Available:**
  * `module::symbol` or CLI/API/build target introduced for downstream tasks.
-->

### Task 000 — Initialize AI_Default workflow template
* **Date:** 2026-12-31
* **Changes:**
  * Bootstrapped repository with `AGENTS.md`, `CLAUDE.md`, `PROGRESS.md`, `docs/memory/`, `docs/adr/`, `.agents/skills/`, `.github/` templates, and boundary/health verification scripts.
* **Public Interfaces / Targets Available:**
  * `scripts/check-workflow-health.{ps1,sh}`
  * `scripts/check-boundary.{ps1,sh}`
  * `scripts/setup-github-labels.{ps1,sh}`

### Process Bootstrap — Product specification and milestone plan
* **Date:** 2026-12-31
* **Changes:**
  * Configured the imported workflow for Lumara: commands, paths, boundary rules, memory notes, and ignore rules for customer data.
  * Wrote `README.md` (product specification) and `MILESTONES.md` (ordered epics).
* **Public Interfaces / Targets Available:**
  * None yet. Package scaffolding is Milestone 1 (`epic:project-scaffold`).
