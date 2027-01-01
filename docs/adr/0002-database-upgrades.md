# ADR-0002: Numbered Upgrades in Lumara Instead of Alembic

* **Status:** Accepted
* **Date:** 2027-01-01
* **Related Tasks / PRs:** `#26`, used by `#28`

## Context
Almost every milestone adds or changes tables, and customers keep their database when they replace `Lumara.exe`. The database must then be brought up to date at launch, without a technician and without losing a record. Tests with SQLite 3.50 showed what can go wrong:

* SQLite cannot change the type of a column, so the table must be replaced. With `foreign_keys = ON`, dropping the old table deleted every record linked to it. SQLite ignores the setting inside a transaction.
* With Python's default settings, tables from a failed transaction stayed behind.
* Several windows can start at the same moment and try to run the same upgrade.
* Opening a database of another program in `WAL` mode already changed its file.

## Decision
* **Each change is a numbered `Upgrade`** in `src/lumara/adapters/database/upgrades.py` with its own SQL. A released upgrade never changes again, and never uses `tables.py`.
* **The database records what it has.** The table `schema_upgrades` holds the number, name, and time of each finished upgrade.
* **All missing upgrades run in one transaction**, which takes its turn with `BEGIN IMMEDIATE` and then reads the finished upgrades again. Either all of them are saved, or the file stays as it was.
* **Links are not checked while tables are replaced.** `PRAGMA foreign_key_check` checks all of them before the commit.
* **Lumara looks before it opens.** A database of another program, of a newer version, or with another history is refused, and not one byte of it changes.

## Alternatives Considered
* **Alembic:** It is the usual choice for servers. It is a second library, and its script files would have to be found inside the `.exe`. It does not solve the problems above by itself, so the same connection settings and checks would still be needed.
* **Comparing the database with `tables.py` and changing what differs:** A renamed column looks like one that was removed and one that was added, so its values would be lost.
* **One transaction for each upgrade:** A failure in the middle would leave a database that neither the old nor the new version of Lumara can open.
* **Copying all records into a new file:** It needs twice the space, and a second window could still save into the old file.

## Consequences
* **Positive:** A failed upgrade can simply be tried again, also with the old version of Lumara. There is no extra library and no extra file in the `.exe`.
* **Trade-offs / Risks:** Every change to a table is written twice, as SQL in an upgrade and in `tables.py`. An upgrade cannot be undone once it is saved, so Milestone 12 adds a backup before it. The checks of links and journal mode are SQLite's own, so Milestone 75 needs its own version for PostgreSQL.
* **Guardrails:** `find_schema_differences` in `tests/database_checks.py` builds one database from the upgrades and one from `tables.py`, and a test fails when they differ. Another test checks that `upgrades.py` does not import `tables.py`.
