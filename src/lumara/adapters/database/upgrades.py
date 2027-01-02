"""Brings the tables of an existing database up to date without losing a record.

A released upgrade never changes, because databases out there have already run it. So this module
does not use `tables.py`, which always describes the newest tables.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Column, Connection, Integer, MetaData, Table, Text, insert, inspect, select

from lumara.adapters.database.columns import UtcTimestamp
from lumara.adapters.database.connection import Access, Database
from lumara.engine.ports.clock import Clock
from lumara.engine.records import StorageError

# Records the finished upgrades in each database. It can never change, because every version of
# Lumara has to read it before anything else.
FINISHED_UPGRADES = Table(
    "schema_upgrades",
    MetaData(),
    Column("number", Integer, primary_key=True),
    Column("name", Text, nullable=False),
    Column("finished_at", UtcTimestamp, nullable=False),
    sqlite_strict=True,
)


@dataclass(frozen=True)
class Upgrade:
    """One change to the tables.

    Attributes:
        number: Its place in the order, starting at 1.
        name: A short description, such as "add customers".
        apply: Changes the tables with its own SQL. It must not commit, and it saves a time through
            `UtcTimestamp`, because SQLite writes times in another format.
    """

    number: int
    name: str
    apply: Callable[[Connection], None]


@dataclass(frozen=True)
class UpgradeResult:
    """What happened to the database.

    Attributes:
        before: The number of the last finished upgrade, or 0 when there was none.
        after: The same number afterwards.
        created: Whether the database was new.
    """

    before: int
    after: int
    created: bool = False


def _add_users(connection: Connection) -> None:
    """Create the table for the people who can sign in."""
    connection.exec_driver_sql("""
        CREATE TABLE users (
            id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            row_version INTEGER NOT NULL,
            username TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            must_change_password INTEGER NOT NULL,
            is_active INTEGER NOT NULL,
            CONSTRAINT pk_users PRIMARY KEY (id),
            CONSTRAINT uq_users_username UNIQUE (username),
            CONSTRAINT ck_users_row_version CHECK (row_version >= 1)
        ) STRICT
    """)


# Add new upgrades at the end. A test compares their result with `tables.py`.
UPGRADES: tuple[Upgrade, ...] = (Upgrade(1, "add users", _add_users),)


def upgrade_database(path: Path, upgrades: Sequence[Upgrade], clock: Clock) -> UpgradeResult:
    """Apply every upgrade that the database does not have yet, or none of them.

    Args:
        path: The database file. It is created when it is missing.
        upgrades: All upgrades that this version of Lumara knows.
        clock: Gives the time of each finished upgrade.

    Raises:
        ValueError: If the upgrades are not numbered 1, 2, 3, and so on.
        StorageError: If the database does not belong to this version of Lumara, or an upgrade
            fails. The database is then unchanged.
    """
    if [upgrade.number for upgrade in upgrades] != list(range(1, len(upgrades) + 1)):
        raise ValueError("Upgrades must be numbered from 1 without gaps")
    # Most starts end here, without waiting for a window that is saving.
    with closing(Database(path, Access.LOOK)) as file, file.read() as connection:
        finished = _count_finished(connection, path, upgrades)
    if finished == len(upgrades):
        return UpgradeResult(finished, finished)
    with closing(Database(path, Access.UPGRADE)) as database, database.write() as connection:
        # Another window may have finished the same upgrades while this one waited for its turn.
        finished = _count_finished(connection, path, upgrades)
        created = finished is None
        if created:
            FINISHED_UPGRADES.create(connection)
        before = finished or 0
        _apply(connection, upgrades[before:], clock)
    return UpgradeResult(before, len(upgrades), created)


def _count_finished(connection: Connection, path: Path, upgrades: Sequence[Upgrade]) -> int | None:
    """Return how many upgrades the database has, or None when it is new.

    Raises:
        StorageError: If this version of Lumara cannot use the database.
    """
    tables = inspect(connection).get_table_names()
    if not tables:
        return None
    if FINISHED_UPGRADES.name not in tables:
        raise StorageError(
            f"The database {path} does not belong to Lumara. Move it to another folder, and start "
            "Lumara again."
        )
    columns = FINISHED_UPGRADES.c
    rows = connection.execute(select(columns.number, columns.name).order_by(columns.number))
    finished = [(row.number, row.name) for row in rows]
    known = [(upgrade.number, upgrade.name) for upgrade in upgrades]
    # Compare only the part that both have. What comes after it is newer on one of the two sides.
    shared = min(len(finished), len(known))
    if finished[:shared] != known[:shared]:
        raise StorageError(f"The database {path} does not fit this version of Lumara.")
    if len(finished) > len(known):
        raise StorageError(
            f"The database {path} was already used by a newer version of Lumara. Install the "
            "newest version to open it."
        )
    return len(finished)


def _apply(connection: Connection, upgrades: Sequence[Upgrade], clock: Clock) -> None:
    """Apply upgrades in order, and make sure that no record lost its link to another one.

    Raises:
        StorageError: If a record now links to one that does not exist.
    """
    for upgrade in upgrades:
        upgrade.apply(connection)
        row = {"number": upgrade.number, "name": upgrade.name, "finished_at": clock.now()}
        connection.execute(insert(FINISHED_UPGRADES).values(row))
    # Nothing else checks the links here, because the connection was opened without that check.
    if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
        raise StorageError(
            "Lumara could not update its database, because some records would have lost their link "
            "to others. Nothing was changed."
        )
