---
name: execute-task
description: >-
  Execute strictly one ready backlog task end-to-end (orient, select and lock, branch,
  implement, test, self-review, update PROGRESS.md, open PR, post execution log).
  Use when asked to work on the backlog, pick the next task, or implement a specific issue/task ID.
---

# Execute Task Skill (Worker Mode)

Follow `AGENTS.md` Section 3.2 strictly. Process **exactly ONE task per session** so context stays clean and diffs remain reviewable.

## Steps

1. **Orient**
   * Read `AGENTS.md`, `PROGRESS.md`, and `docs/memory/INDEX.md` (open any memory note relevant to the task's domain, data sources, or dev environment).
   * Check `git status` to ensure no uncommitted user changes will be overwritten.

2. **Select & Lock**
   * Sync the default branch (`git checkout <default>`; `git pull --ff-only` when remote exists).
   * **GitHub Mode:**
     * Query `gh issue list --state open --label "agent-task" --label "status:todo" --json number,title,body,labels --limit 100`.
     * Pick the lowest-numbered issue (or requested `#N`) where every ID in `depends_on` has `state == CLOSED` (check with `gh issue view <dep> --json state --jq .state`).
     * If none qualify, report `NO_READY_TASKS` and stop.
     * Lock immediately: `gh issue edit <N> --remove-label "status:todo" --add-label "status:in-progress" --add-label "agent:<agent>"`.
   * **Local Mode:**
     * Scan `tasks/*.md` (excluding `_TEMPLATE.md`) for lowest-numbered `status: todo` task whose `depends_on` all have `status: done`.
     * If none qualify, report `NO_READY_TASKS` and stop.
     * Update frontmatter to `status: in-progress` and `assigned_agent: "<agent>"`.
   * Create an isolated branch: `git checkout -b <type>/issue-<N>-<slug>`.

3. **Implement Strictly Within Spec**
   * Read every file listed in `context_files`.
   * Implement only what the Technical Specification requires; respect Core Domain vs. Thin Shell boundary isolation (`AGENTS.md` Section 4.1), binding domain rules (Section 4.2), and code/documentation standards (Section 5).
   * Write automated tests covering happy paths, exact boundary thresholds, golden reference values, and fail-closed invalid/missing-input paths.
   * Never hit live user servers, live data directories, or real credentials during testing.

4. **Verify (All Must Exit `0`)**
   * Run every command in the task's `verify_cmd`.
   * Run the full test suite, linter/static analysis, and `scripts/check-boundary.{ps1,sh}`.
   * Do not silence, weaken, or skip failing tests. Fix root causes until all checks pass with zero new warnings.

5. **Self-Review & Knowledge Capture**
   * Run `git diff` and audit against `.agents/skills/code-review/SKILL.md` (spec match, edge cases, secret hygiene, docstrings, constant rationales, control-flow comments).
   * If you discovered a non-obvious environment trap, external data quirk, calibration finding, or failed approach, capture it in `docs/memory/` via `.agents/skills/record-memory/SKILL.md`.
   * If a major architectural choice was made, add an ADR under `docs/adr/`.

6. **Document, Commit, Push & Open PR**
   * Append a concise entry for `#N` to `PROGRESS.md` (date, changes, public interfaces/targets added).
   * Stage and inspect `git diff --cached` (verify zero secrets or scratch files), then commit with `<type>(<scope>): <summary> (#<N>)`.
   * **GitHub Mode:**
     * `git push -u origin <branch>`
     * `gh pr create --base <default> --head <branch> --title "<type>(<scope>): <summary> (#<N>)" --body-file <pr_body_file>` (using `.github/PULL_REQUEST_TEMPLATE.md` and `Closes #<N>`).
     * Post an **Execution Log** comment on `#N` (`gh issue comment <N>`) with UTC timestamp, agent name, branch, commit SHA, PR URL, and every verification command + pass count.
     * Swap label: `gh issue edit <N> --remove-label "status:in-progress" --add-label "status:in-review"`.
     * Stop and report the PR URL. **Never push directly to default branch or self-merge.**
   * **Local Mode:**
     * Append the Execution Log to `tasks/<file>.md`, set `status: in-review`, commit on the feature branch, and report branch + verification results to the user.

## Handling Blockers
If an unresolvable blocker arises, post exact evidence and options on the issue/task, swap `status:in-progress` to `status:blocked`, write a handoff note (`docs/HANDOFF_TEMPLATE.md`) if partial work exists, and report to the user.
