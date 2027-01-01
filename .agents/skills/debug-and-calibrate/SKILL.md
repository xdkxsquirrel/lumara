---
name: debug-and-calibrate
description: >-
  Investigate bugs systematically with reproduce-first regression tests, and calibrate
  heuristics, parsers, detectors, or scoring models via offline corpus replay.
  Use when diagnosing a failure, fixing a regression, or tuning pattern/heuristic logic.
---

# Debug & Calibrate Skill

Avoid shotgun trial-and-error edits. Reproduce deterministically, isolate root causes, calibrate on real corpora, and lock fixes with regression tests.

## Part A: Systematic Bug Debugging

1. **Reproduce in Isolation First**
   * Check `docs/memory/dev-environment.md` before running servers or scripts so live user data and ports stay untouched.
   * Run the minimal command that reproduces the bug and capture exact stdout/stderr, exit code, and inputs.

2. **Write a Failing Regression Test Before Fixing**
   * Convert the reproduction into an automated unit/integration test asserting the expected behavior (including exact unrounded boundaries or computed UI state where relevant).
   * Run the test and confirm it fails for the exact reported reason.

3. **Isolate Root Cause**
   * Trace data flow from the thin shell into the core domain. Check for stale caches, unversioned schemas, silent type coercion, missing-data defaults, or shell/encoding traps.
   * Fix the root cause cleanly — never patch symptoms with brittle special cases or loosen existing assertions.

4. **Verify & Capture Lessons**
   * Confirm the new regression test and the entire suite pass with zero warnings.
   * If the bug stemmed from a subtle environment quirk, external data flaw, or UI testing trap, record it via `.agents/skills/record-memory/SKILL.md`.

## Part B: Offline Corpus Calibration (Parsers, Detectors, Scoring, Heuristics)

Whenever modifying pattern matching, classification, extraction, or ranking logic:

1. **Cache a Representative Reference Corpus Offline**
   * Never judge a heuristic change from 2–3 hand-picked examples. Replay against a cached reference dataset (or full benchmark suite) offline.

2. **Diff Every Changed Verdict**
   * Compare before/after outputs across the entire corpus and inspect **every** item whose verdict, classification, or score changed.
   * Verify each change is an intentional improvement, not an unintended false positive or false negative.

3. **Version Caches & Document Dead Ends**
   * Bump the extractor/detector/engine version constant so persisted caches automatically re-evaluate stale entries.
   * Record the calibration summary (date, corpus size, precision/breakdown) AND any pattern ideas that failed (with concrete false-positive examples) in `docs/memory/` so future sessions do not re-try rejected approaches.
