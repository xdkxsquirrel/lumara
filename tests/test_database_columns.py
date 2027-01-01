"""Checks that IDs and times are read back exactly as saved, and that wrong values are refused."""

from __future__ import annotations

import traceback
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Column, ForeignKey, Integer, MetaData, Text, insert, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import StatementError
from sqlalchemy.schema import CreateTable

from fakes import START
from lumara.adapters.database.columns import UtcTimestamp, UuidText, record_table
from lumara.adapters.database.connection import Database
from lumara.adapters.database.tables import NAMING_RULE
from lumara.engine.records import StorageError

RECORD_ID = UUID("0F8FAD5B-D9CB-469F-A165-70867728950E")
ID_TEXT = "0f8fad5b-d9cb-469f-a165-70867728950e"
# Python on Windows knows no time zone names, so the tests use fixed offsets.
MOUNTAIN = timezone(timedelta(hours=-6))
INDIA = timezone(timedelta(hours=5, minutes=30))

TABLES = MetaData(naming_convention=NAMING_RULE)
VISIT = record_table(
    "visit",
    TABLES,
    Column("happened_at", UtcTimestamp),
    Column("earlier_id", UuidText, ForeignKey("visit.id")),
    Column("minutes", Integer),
    Column("note", Text),
)


class UnclearZone(tzinfo):
    """A time zone that does not know its offset."""

    def utcoffset(self, time: datetime | None) -> None:
        """Return nothing, which Python allows."""


@pytest.fixture(name="database")
def database_fixture(tmp_path: Path) -> Iterator[Database]:
    """Yield a database with the made-up table, and close it afterwards."""
    database = Database(tmp_path / "lumara.db")
    with database.write() as connection:
        TABLES.create_all(connection)
    yield database
    database.close()


def add_visit(database: Database, number: int = 1, **values: object) -> None:
    """Save a visit. The standard columns are filled in unless they are given."""
    standard = {"id": UUID(int=number), "created_at": START, "updated_at": START, "row_version": 1}
    with database.write() as connection:
        connection.execute(insert(VISIT).values({**standard, **values}))


def stored_text(database: Database, column: str) -> object:
    """Return what the file itself holds, without any conversion."""
    with database.read() as connection:
        return connection.exec_driver_sql(f"SELECT {column} FROM visit").scalar_one()


# --- Saving and reading --------------------------------------------------------------------


def test_id_is_stored_as_readable_text(database: Database) -> None:
    """The log shows IDs in this form, so that one can be searched for in the database."""
    add_visit(database, id=RECORD_ID)
    assert stored_text(database, "id") == ID_TEXT
    with database.read() as connection:
        found = connection.scalars(select(VISIT.c.id).where(VISIT.c.id == RECORD_ID)).all()
    assert found == [RECORD_ID]
    assert isinstance(found[0], UUID)


@pytest.mark.parametrize(
    ("time", "text"),
    [
        (datetime(2026, 7, 1, 18, tzinfo=UTC), "2026-07-01T18:00:00.000000Z"),
        (datetime(2026, 7, 1, 12, tzinfo=MOUNTAIN), "2026-07-01T18:00:00.000000Z"),
        (datetime(2026, 1, 1, 3, tzinfo=INDIA), "2025-12-31T21:30:00.000000Z"),
        (datetime(2026, 7, 1, 18, 30, 15, 7, UTC), "2026-07-01T18:30:15.000007Z"),
        (datetime(987, 5, 4, tzinfo=UTC), "0987-05-04T00:00:00.000000Z"),
    ],
    ids=["whole-hour", "other-offset", "other-year", "microseconds", "early-year"],
)
def test_time_is_stored_in_utc(time: datetime, text: str, database: Database) -> None:
    """The same moment comes back, whatever time zone it was saved from."""
    add_visit(database, happened_at=time)
    assert stored_text(database, "happened_at") == text
    with database.read() as connection:
        found = connection.scalars(select(VISIT.c.happened_at)).one()
    assert found == time
    assert found.tzinfo is UTC


def test_empty_values_stay_empty(database: Database) -> None:
    """A field that is not filled in yet does not become a made-up value."""
    add_visit(database)
    with database.read() as connection:
        row = connection.execute(select(VISIT.c.happened_at, VISIT.c.earlier_id)).one()
    assert tuple(row) == (None, None)


def test_sorted_text_gives_the_order_of_events(database: Database) -> None:
    """SQLite sorts and compares the text, and knows nothing about times."""
    second = datetime(2026, 7, 1, 18, 0, 1, tzinfo=UTC)
    times = [
        datetime(987, 5, 4, tzinfo=UTC),
        # 17:59 in UTC, although its clock shows the latest time of all.
        datetime(2026, 7, 1, 23, 29, tzinfo=INDIA),
        second - timedelta(microseconds=1),
        second,
        second + timedelta(microseconds=1),
        datetime(2026, 7, 1, 12, 30, tzinfo=MOUNTAIN),
    ]
    for number, time in enumerate(reversed(times), start=1):
        add_visit(database, number, happened_at=time)
    column = VISIT.c.happened_at
    with database.read() as connection:
        assert connection.scalars(select(column).order_by(column)).all() == times
        earlier = select(column).where(column < second.astimezone(MOUNTAIN)).order_by(column)
        assert connection.scalars(earlier).all() == times[:3]


# --- Refused values ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "error_type"),
    [
        ("earlier_id", "Jane Example", TypeError),
        ("earlier_id", ID_TEXT, TypeError),
        ("earlier_id", 424_242, TypeError),
        ("happened_at", "2026-07-01T18:00:00.000000Z", TypeError),
        ("happened_at", date(2026, 7, 1), TypeError),
        ("happened_at", datetime(2026, 7, 1, 18), ValueError),
        ("happened_at", datetime(2026, 7, 1, 18, tzinfo=UnclearZone()), ValueError),
    ],
    ids=["name", "id-text", "number", "time-text", "date", "no-time-zone", "unclear-zone"],
)
def test_wrong_value_is_refused(
    column: str, value: object, error_type: type[Exception], database: Database
) -> None:
    """A wrong value never reaches the file, and no error repeats it."""
    with pytest.raises(StorageError) as raised:
        add_visit(database, **{column: value})
    cause = raised.value.__cause__
    assert isinstance(cause, StatementError)
    assert type(cause.orig) is error_type
    assert str(value) not in "".join(traceback.format_exception(raised.value))
    with database.read() as connection:
        assert connection.execute(select(VISIT)).all() == []


@pytest.mark.parametrize(
    "values",
    [
        {"minutes": "not a number"},
        {"row_version": 0},
        {"row_version": None},
        {"created_at": None},
        {"updated_at": None},
        {"id": None},
        {"earlier_id": RECORD_ID},
    ],
    ids=["text-number", "version-0", "no-version", "no-created", "no-updated", "no-id", "no-link"],
)
def test_database_refuses_bad_records(values: dict[str, object], database: Database) -> None:
    """The file protects itself, even from a mistake in Lumara."""
    with pytest.raises(StorageError):
        add_visit(database, **values)
    with database.read() as connection:
        assert connection.execute(select(VISIT)).all() == []


# --- Damaged values ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "text", "what"),
    [
        ("earlier_id", "Jane Example", "an ID"),
        ("earlier_id", ID_TEXT.upper(), "an ID"),
        ("earlier_id", ID_TEXT.replace("-", ""), "an ID"),
        ("happened_at", "Jane Example", "a time"),
        ("happened_at", "2026-07-01 18:00:00", "a time"),
        ("happened_at", "2026-07-01T18:00:00.000000", "a time"),
        ("happened_at", "2026-07-01T18:00:00Z", "a time"),
        ("happened_at", "2026-07-01T12:00:00.000000-06:00", "a time"),
        # Python cannot convert these two to UTC, because the result would be before the year 1.
        ("happened_at", "0001-01-01T00:00:00.000000+06:00", "a time"),
        ("happened_at", "0001-01-01T00:00:00.000000", "a time"),
    ],
)
def test_text_in_another_format_is_reported(
    column: str, text: str, what: str, database: Database
) -> None:
    """Reading it anyway could give a wrong time, or an ID that no search finds."""
    add_visit(database)
    with database.write() as connection:
        # A real foreign key would refuse most of these IDs, but a damaged file can hold them.
        connection.exec_driver_sql("PRAGMA defer_foreign_keys = ON")
        connection.exec_driver_sql(f"UPDATE visit SET {column} = ?", (text,))
        with pytest.raises(StorageError) as raised:
            connection.execute(select(VISIT.c[column])).all()
        connection.exec_driver_sql(f"UPDATE visit SET {column} = NULL")
    message = f"Lumara cannot read {what} in its database, because it is damaged."
    assert str(raised.value) == message
    assert text not in "".join(traceback.format_exception(raised.value))


# --- The remote database -------------------------------------------------------------------


def test_table_also_fits_postgresql() -> None:
    """The same definition gives plain columns there, without SQLite's own settings."""
    statement = str(CreateTable(VISIT).compile(dialect=postgresql.dialect()))
    assert "STRICT" not in statement
    lines = {line.strip(" ,\t") for line in statement.splitlines()}
    assert {
        "id TEXT NOT NULL",
        "created_at TEXT NOT NULL",
        "row_version INTEGER NOT NULL",
        "happened_at TEXT",
        "CONSTRAINT pk_visit PRIMARY KEY (id)",
        "CONSTRAINT ck_visit_row_version CHECK (row_version >= 1)",
        "CONSTRAINT fk_visit_earlier_id FOREIGN KEY(earlier_id) REFERENCES visit (id)",
    } <= lines
