---
name: code-review
description: >-
  Perform an adversarial, thorough self-review or Pull Request review against
  AGENTS.md standards, task specifications, boundary isolation, security hygiene,
  and test rigor. Use before opening a PR or when reviewing a branch or PR.
---

# Code Review Skill (Review / Audit Mode)

Act as a skeptical senior reviewer. Verify claims directly against the code and command output rather than trusting summaries.

## Audit Checklist

1. **Specification & Scope Fidelity**
   * Compare `git diff <default>...HEAD` against the task's Technical Specification and Acceptance Criteria.
   * Flag missing edge cases, silent spec drift, or unrelated drive-by refactors.

2. **Architectural Boundaries & Domain Invariants**
   * Run `scripts/check-boundary.{ps1,sh}` and verify core domain modules contain zero UI, web framework, database-driver, or OS-shell dependencies.
   * Check `docs/memory/domain-rules.md` and verify every binding invariant is enforced and fails closed (`UNVERIFIED` / error) when inputs are missing or stale.

3. **Correctness, Edge Cases & Error Handling**
   * Check null/empty/zero/negative/NaN/overflow/off-by-one boundaries and unrounded threshold comparisons.
   * Verify errors are handled explicitly (no silent `catch {}`, ignored return codes, or swallowed failures).
   * Verify switches/match statements handle all enum/union variants explicitly.
   * Check concurrency, caching/invalidation versions, and resource cleanup (files, handles, connections).

4. **Test Quality & Independent Verification**
   * Run the task's `verify_cmd`, full test suite, and linter independently — confirm exit `0` with zero new warnings.
   * Confirm tests actually assert real behavior (not tautological mocks, weakened assertions, or skipped tests).
   * For heuristics/parsers/classifiers, verify offline corpus replay results were inspected.

5. **Security, Secrets & Environment Hygiene**
   * Scan diff for hardcoded secrets, tokens, `.env` files, personal emails, absolute user-home paths, or live-data contamination.
   * Check input validation, injection surfaces (SQL, shell, HTML/XSS, path traversal), and unsafe deserialization.

6. **Documentation & State Updates**
   * Verify docstrings, constant number rationales, and control-flow comments meet `AGENTS.md` Section 5.3 without noisy syntax narration.
   * Verify `PROGRESS.md` reflects new interfaces/targets accurately.

## Output Format

Report findings ordered by severity with clickable file/line links:
1. **Blocking** — Bugs, failed invariants, security issues, boundary violations, missing/broken tests (must fix before merge).
2. **Important** — Edge cases, maintainability risks, missing docstrings/rationales, incomplete error handling.
3. **Suggestion** — Optional clarity or performance improvements.
4. **Verification Summary** — Exact commands executed and pass/fail status.
