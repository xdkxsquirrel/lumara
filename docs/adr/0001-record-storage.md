# ADR-0001: One Storage Port for Versioned Records

* **Status:** Accepted
* **Date:** 2026-12-31
* **Related Tasks / PRs:** `#23`, used by `#27` and `#28`. `#61` added `find`

## Context
Lumara starts with a local SQLite database and moves to a shared PostgreSQL database in Milestones 74 to 82. Services must not notice the move. Two people will then edit the same customer, and a silent overwrite would lose the work of one of them. Later milestones add more than a dozen kinds of record, and some changes must be saved together, such as a customer change and its entry in the change history (Milestone 22).

## Decision
* **Business records stay plain.** A customer is a frozen dataclass with business fields only.
* **Storage wraps them in `Stored`**, which adds the ID, the two times, and `row_version`.
* **`row_version` detects conflicts.** A save works only when the stored version is still the one that was loaded. Otherwise it raises `StaleRecordError` and changes nothing.
* **One `Storage` port serves every kind of record.** It opens a read or a write transaction, and `get`, `add`, and `save` take any registered dataclass. Everything in one write transaction is saved together, or not at all.
* **`find` returns the records with exactly the given values**, such as the user with one username. It is meant for exact values and short lists.
* **Long lists, sorting, and searches get their own ports**, in the milestones that need them.

## Alternatives Considered
* **ID, times, and version as fields of every record:** A new customer has none of them yet, so each field could be empty, and every use would have to check for that.
* **One repository class per table:** The same `get`, `add`, and `save` would be written and tested for each table, and saving two kinds of record together would need something extra on top.
* **Locking a record while someone edits it:** A person who goes to lunch with an open form would block everyone else, and a lock can stay behind after a crash.
* **Comparing `updated_at` instead of a version:** Two saves can happen at the same moment, and the clocks of two computers differ.

## Consequences
* **Positive:** A new kind of record needs a dataclass, a table, and an upgrade, but no new storage code. One set of contract tests covers every database.
* **Trade-offs / Risks:** Business fields are read through `.value`, such as `customer.value.display_name`. A conflict is found when saving, not when opening the form, so the screen must keep the user's input (Milestone 78 shows both versions).
* **Guardrails:** `.ai/boundary-rules.json` and `tests/layer_checks.py` keep database libraries out of the engine. `tests/test_records.py` checks that Mypy refuses a save inside a read.
