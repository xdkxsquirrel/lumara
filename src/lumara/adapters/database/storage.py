"""Saves and loads business records in SQL tables."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import fields
from typing import Any, TypeVar, get_type_hints
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, Table, insert, select, update

from lumara.adapters.database.connection import Database
from lumara.engine.ports.clock import Clock
from lumara.engine.ports.storage import ReadTransaction, Storage, WriteTransaction
from lumara.engine.records import RecordNotFoundError, StaleRecordError, Stored

ValueT = TypeVar("ValueT")


class SqlStorage(Storage):
    """Keeps each kind of record in its own table.

    An error from the database itself ends the block, and then becomes a `StorageError`.
    """

    def __init__(self, database: Database, tables: Mapping[type, Table], clock: Clock) -> None:
        """Connect the parts without opening the database.

        Args:
            database: Where the records are. Its tables must already exist.
            tables: The dataclass of each business record, and its table.
            clock: Gives the time of each save.
        """
        self._database = database
        self._tables = tables
        self._clock = clock

    @contextmanager
    def read(self) -> Iterator[ReadTransaction]:
        """Open a transaction that cannot change anything."""
        with self._database.read() as connection:
            yield _SqlRead(connection, self._tables)

    @contextmanager
    def write(self) -> Iterator[WriteTransaction]:
        """Open a transaction that saves all of its changes at the end of the block."""
        with self._database.write() as connection:
            yield _SqlWrite(connection, self._tables, self._clock)

    def close(self) -> None:
        """Close the database."""
        self._database.close()


class _SqlRead(ReadTransaction):
    """Loads records through one connection."""

    def __init__(self, connection: Connection, tables: Mapping[type, Table]) -> None:
        """Remember the connection, which the caller opens and closes."""
        self._connection = connection
        self._tables = tables

    def get(self, kind: type[ValueT], record_id: UUID) -> Stored[ValueT]:
        """Return one record, or raise `RecordNotFoundError`."""
        table = self._table(kind)
        query = select(table).where(table.c.id == record_id)
        row = self._connection.execute(query).mappings().one_or_none()
        if row is None:
            raise RecordNotFoundError(kind, record_id)
        return _stored(kind, row)

    def find(self, kind: type[ValueT], /, **fields: object) -> list[Stored[ValueT]]:
        """Return every record that has exactly these values, in the order of the first save."""
        table = self._table(kind)
        _check_values(kind, fields)
        # SQLAlchemy turns a comparison with None into IS NULL.
        matches = [table.c[name] == value for name, value in fields.items()]
        query = select(table).where(*matches).order_by(table.c.created_at, table.c.id)
        return [_stored(kind, row) for row in self._connection.execute(query).mappings()]

    def _table(self, kind: type) -> Table:
        """Return the table for a kind of record.

        Raises:
            TypeError: If there is none, which is a mistake in Lumara and not in the data.
        """
        table = self._tables.get(kind)
        if table is None:
            raise TypeError(f"{kind.__name__} has no table")
        return table


class _SqlWrite(_SqlRead, WriteTransaction):
    """Loads and saves records through one connection."""

    def __init__(self, connection: Connection, tables: Mapping[type, Table], clock: Clock) -> None:
        """Remember the connection, which the caller opens and closes."""
        super().__init__(connection, tables)
        self._clock = clock

    def add(self, value: ValueT) -> Stored[ValueT]:
        """Save a new record."""
        table, now = self._table(type(value)), self._clock.now()
        record = Stored(id=uuid4(), value=value, created_at=now, updated_at=now, row_version=1)
        standard = {"id": record.id, "created_at": now, "updated_at": now, "row_version": 1}
        self._connection.execute(insert(table).values({**_field_values(value), **standard}))
        return record

    def save(self, record: Stored[ValueT]) -> Stored[ValueT]:
        """Replace the value of a record, unless someone else saved it first."""
        kind = type(record.value)
        table, now, version = self._table(kind), self._clock.now(), record.row_version + 1
        change = (
            update(table)
            # Finds no row when someone else has already raised the version.
            .where(table.c.id == record.id, table.c.row_version == record.row_version)
            .values({**_field_values(record.value), "updated_at": now, "row_version": version})
            .returning(table.c.created_at)
        )
        created_at = self._connection.execute(change).scalar_one_or_none()
        if created_at is None:
            # Raises an error of its own when the record does not exist at all.
            self.get(kind, record.id)
            raise StaleRecordError(kind, record.id)
        return Stored(record.id, record.value, created_at, now, version)


def _stored(kind: type[ValueT], row: RowMapping) -> Stored[ValueT]:
    """Return the record that one row of its table holds."""
    return Stored(
        id=row["id"],
        value=kind(**{name: row[name] for name in _field_names(kind)}),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        row_version=row["row_version"],
    )


def _check_values(kind: type, values: Mapping[str, object]) -> None:
    """Refuse values that no record of this kind can have.

    The type checker cannot see such a mistake in a search. SQLite would find nothing, or even
    convert the value and find another record.

    Raises:
        TypeError: If the dataclass has no such field, or the field has another type.
    """
    names, types = _field_names(kind), get_type_hints(kind)
    for name, value in values.items():
        if name not in names:
            raise TypeError(f"{kind.__name__} has no field {name}")
        if not isinstance(value, types[name]):
            # The message leaves out the value, because it could be private.
            raise TypeError(f"{kind.__name__}.{name} cannot be of type {type(value).__name__}")


def _field_names(kind: type) -> list[str]:
    """Return the names of the fields, which are also the names of the columns."""
    return [field.name for field in fields(kind)]


def _field_values(value: object) -> dict[str, Any]:
    """Return the value of each field as it is. `dataclasses.asdict` would also change those."""
    return {name: getattr(value, name) for name in _field_names(type(value))}
