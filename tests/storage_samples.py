"""Made-up records, each database that the storage contract is checked on, and a real one."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from uuid import UUID

from sqlalchemy import Column, ForeignKey, Integer, MetaData, Text

from lumara.adapters.database.columns import (
    ChoiceText,
    UtcTimestamp,
    UuidText,
    YesNo,
    record_table,
)
from lumara.adapters.database.connection import Database
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.database.tables import NAMING_RULE
from lumara.adapters.database.tables import RECORD_TABLES as LUMARA_TABLES
from lumara.adapters.database.upgrades import UPGRADES, upgrade_database
from lumara.engine.ports.clock import Clock
from lumara.engine.ports.storage import Storage


class Group(Enum):
    """Why someone is in the list."""

    CUSTOMER = "customer"
    PARTNER = "partner"


@dataclass(frozen=True)
class Person:
    """Someone with optional details."""

    name: str
    phone: str | None = None
    visits: int = 0
    last_visit: datetime | None = None
    group: Group = Group.CUSTOMER
    is_active: bool = True


@dataclass(frozen=True)
class Note:
    """A text about a person."""

    person_id: UUID
    body: str


TABLES = MetaData(naming_convention=NAMING_RULE)
RECORD_TABLES = {
    Person: record_table(
        "person",
        TABLES,
        Column("name", Text, nullable=False),
        Column("phone", Text),
        Column("visits", Integer, nullable=False),
        Column("last_visit", UtcTimestamp),
        Column("group", ChoiceText(Group), nullable=False),
        Column("is_active", YesNo, nullable=False),
    ),
    Note: record_table(
        "note",
        TABLES,
        Column("person_id", UuidText, ForeignKey("person.id"), nullable=False),
        Column("body", Text, nullable=False),
    ),
}

# Opens the same database again with each call, as another Lumara window does.
OpenWindow = Callable[[], AbstractContextManager[Storage]]


def create_sqlite(folder: Path, clock: Clock) -> OpenWindow:
    """Create an empty SQLite database in a folder."""
    path = folder / "lumara.db"
    with closing(Database(path)) as database, database.write() as connection:
        TABLES.create_all(connection)

    @contextmanager
    def open_window() -> Iterator[Storage]:
        """Open the database, and close it after the block."""
        with closing(SqlStorage(Database(path), RECORD_TABLES, clock)) as storage:
            yield storage

    return open_window


@contextmanager
def open_lumara(path: Path, clock: Clock) -> Iterator[SqlStorage]:
    """Open a database with Lumara's own tables, like a start of Lumara does.

    Args:
        path: The database file. It is created when it is missing.
        clock: Gives the time of each save.
    """
    upgrade_database(path, UPGRADES, clock)
    with closing(SqlStorage(Database(path), LUMARA_TABLES, clock)) as storage:
        yield storage


# Every database that Lumara supports. Milestone 75 adds PostgreSQL here.
DATABASES: dict[str, Callable[[Path, Clock], OpenWindow]] = {"sqlite": create_sqlite}
