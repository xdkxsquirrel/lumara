---
name: record-memory
description: >-
  Capture durable, repo-tracked project knowledge (binding domain rules, dev environment
  pitfalls, calibration results, external data quirks, failed approaches, or ADRs) in
  docs/memory/ and docs/adr/. Use whenever a session uncovers a non-obvious trap,
  invariant, or architectural decision that future sessions must remember.
---

# Record Memory Skill

Keep institutional knowledge versioned in the repository so **every** agent (Antigravity, Claude Code, Codex, Cursor) and human shares the exact same lessons without re-learning costly mistakes.

## When to Write What

* **`docs/memory/<topic-slug>.md`** — Atomic operational or domain knowledge:
  * `domain-rule`: Non-negotiable business rules, binding gates, or terminology.
  * `environment`: Dev/test isolation rules, shell/OS quirks, port/data pitfalls, UI testing traps.
  * `calibration`: Corpus replay procedures, baseline metrics, and **failed heuristic ideas** (so agents don't retry dead ends).
  * `data-quirk`: External API/feed traps, missing fields, mis-scaled values, cross-check invariants.
* **`docs/adr/NNNN-<slug>.md`** — Durable architectural choices (context, chosen design, rejected alternatives, consequences).
* **`PROGRESS.md`** — Chronological log of *what* was built and *which* public interfaces/targets exist (do not put general debugging pitfalls here).

## Steps

1. **Check Existing Notes First**
   * Read `docs/memory/INDEX.md` to see if an existing note already covers the topic. Prefer updating an existing atomic note over creating duplicate notes.

2. **Write or Update the Atomic Note**
   * Copy the structure from `docs/memory/_TEMPLATE.md`:
     * YAML frontmatter: `name`, `description`, `type`, `updated` (`YYYY-MM-DD`).
     * Concise, factual bullet points citing exact commands, thresholds, file paths, or failure modes.
     * Explicit `**Why:**`, `**How to apply:**`, and `Related: [[...]]` footer so future agents know *when* to invoke the rule.
   * Keep each note focused and short (~20–60 lines). Never include secrets, tokens, or personal credentials.

3. **Update the Index**
   * Add or update the single-line summary entry in `docs/memory/INDEX.md`.
   * Keep `docs/memory/INDEX.md` scannable (one line per note) so agents can load it at the start of every session with minimal token cost.

4. **Verify**
   * Run `scripts/check-workflow-health.{ps1,sh}` to confirm all indexed links exist and files are valid.
