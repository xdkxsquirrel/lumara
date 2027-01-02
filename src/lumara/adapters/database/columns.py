"""Column types and the table layout that work the same in SQLite and PostgreSQL.

SQLAlchemy has its own types for all of these. On SQLite they drop the time zone and leave out
the hyphens of an ID, so a time would be hours wrong and the log could not show the ID. A strict
table refuses the types for choices and yes/no values.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Column, Dialect, Integer, MetaData, Table, Text
from sqlalchemy.types import TypeDecorator

from lumara.engine.records import StorageError


class UuidText(TypeDecorator[UUID]):
    """Stores an ID as 36 lowercase characters with hyphens."""

    impl = Text
    # Tells SQLAlchemy that all columns of this type behave the same.
    cache_ok = True

    def process_bind_param(self, value: object, dialect: Dialect) -> str | None:
        """Return the text to store.

        Raises:
            TypeError: If the value is not a `UUID`.
        """
        if value is None:
            return None
        if not isinstance(value, UUID):
            # The message leaves out the value, because it could be private.
            raise TypeError("An ID must be a UUID")
        return str(value)

    def process_result_value(self, value: str | None, dialect: Dialect) -> UUID | None:
        """Return the stored ID.

        Raises:
            StorageError: If the text is not written the way Lumara writes it.
        """
        if value is None:
            return None
        try:
            result = UUID(value)
        except ValueError:
            raise _unreadable("an ID") from None
        # Python also accepts other spellings, but the database does not find an ID in those.
        if str(result) != value:
            raise _unreadable("an ID")
        return result


class UtcTimestamp(TypeDecorator[datetime]):
    """Stores a time as text in UTC, such as 2026-07-01T18:00:00.000000Z.

    Every text has the same length, so sorting the text also sorts the times.
    """

    impl = Text
    # Tells SQLAlchemy that all columns of this type behave the same.
    cache_ok = True

    def process_bind_param(self, value: object, dialect: Dialect) -> str | None:
        """Return the text to store, converted to UTC.

        Raises:
            TypeError: If the value is not a `datetime`.
            ValueError: If the time has no time zone, because its meaning is then unclear.
        """
        if value is None:
            return None
        if not isinstance(value, datetime):
            raise TypeError("A time must be a datetime")
        if value.utcoffset() is None:
            raise ValueError("A time must have a time zone")
        return _stored_text(value.astimezone(UTC))

    def process_result_value(self, value: str | None, dialect: Dialect) -> datetime | None:
        """Return the stored time in UTC.

        Raises:
            StorageError: If the text is not written the way Lumara writes it.
        """
        if value is None:
            return None
        try:
            result = datetime.fromisoformat(value)
        except ValueError:
            raise _unreadable("a time") from None
        # Python also accepts other formats. Those sort wrongly, and can lack the time zone. Only
        # a time in UTC gives the same text again, because every stored text ends with "Z".
        if _stored_text(result) != value:
            raise _unreadable("a time")
        return result


class ChoiceText(TypeDecorator[Enum]):
    """Stores one of a few choices as text, such as the role of a user.

    The database has no rule with the allowed texts, because SQLite can only change such a rule by
    replacing the whole table.
    """

    impl = Text
    # Tells SQLAlchemy that two columns behave the same when their `choices` are the same. It only
    # finds them under the name of the parameter, so the attribute must not be renamed.
    cache_ok = True

    def __init__(self, choices: type[Enum]) -> None:
        """Remember the choices.

        Args:
            choices: The enum. The value of each member is the text to store.

        Raises:
            TypeError: If a value is not text, because it could not be read back.
        """
        super().__init__()
        if not all(isinstance(choice.value, str) for choice in choices):
            raise TypeError(f"Every value of {choices.__name__} must be text")
        self.choices = choices

    def process_bind_param(self, value: object, dialect: Dialect) -> str | None:
        """Return the text to store.

        Raises:
            TypeError: If the value is not a member of the enum.
        """
        if value is None:
            return None
        if not isinstance(value, self.choices):
            raise TypeError(f"A choice must be a {self.choices.__name__}")
        return str(value.value)

    def process_result_value(self, value: str | None, dialect: Dialect) -> Enum | None:
        """Return the stored choice.

        Raises:
            StorageError: If no member of the enum has this text.
        """
        if value is None:
            return None
        try:
            return self.choices(value)
        except ValueError:
            raise _unreadable("a choice") from None


class YesNo(TypeDecorator[bool]):
    """Stores yes as 1 and no as 0."""

    impl = Integer
    # Tells SQLAlchemy that all columns of this type behave the same.
    cache_ok = True

    def process_bind_param(self, value: object, dialect: Dialect) -> int | None:
        """Return the number to store.

        Raises:
            TypeError: If the value is not a `bool`. Another number could be a count that was
                saved in the wrong field.
        """
        if value is None:
            return None
        if not isinstance(value, bool):
            raise TypeError("A yes/no value must be a bool")
        return int(value)

    def process_result_value(self, value: int | None, dialect: Dialect) -> bool | None:
        """Return the stored value.

        Raises:
            StorageError: If the number is neither 0 nor 1.
        """
        if value is None:
            return None
        if value not in (0, 1):
            raise _unreadable("a yes/no value")
        return bool(value)


def record_table(name: str, metadata: MetaData, *columns: Column[Any]) -> Table:
    """Return a table with the columns that every stored record needs.

    Args:
        name: The name of the table.
        metadata: The collection that the table joins.
        *columns: One column for each field of the business record, with the same name.
    """
    return Table(
        name,
        metadata,
        Column("id", UuidText, primary_key=True),
        Column("created_at", UtcTimestamp, nullable=False),
        Column("updated_at", UtcTimestamp, nullable=False),
        Column("row_version", Integer, nullable=False),
        *columns,
        # The first save gives version 1. The naming rule adds the table to the name.
        CheckConstraint("row_version >= 1", name="row_version"),
        # SQLite would otherwise accept any text in a number column. PostgreSQL never does.
        sqlite_strict=True,
    )


def _stored_text(utc_time: datetime) -> str:
    """Return the text for a time that is already in UTC, always with six decimals."""
    return utc_time.replace(tzinfo=None).isoformat(timespec="microseconds") + "Z"


def _unreadable(what: str) -> StorageError:
    """Return the error for stored text that Lumara did not write."""
    return StorageError(f"Lumara cannot read {what} in its database, because it is damaged.")
