"""How services save and load business records, whichever database holds them.

Every problem is reported as a `StorageError`. `find` is meant for exact values and short lists.
Long lists, sorting, and searches get ports of their own.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol, TypeVar
from uuid import UUID

from lumara.engine.records import Stored

ValueT = TypeVar("ValueT")


class ReadTransaction(Protocol):
    """Loads records as they all were at one moment, even while someone else saves."""

    def get(self, kind: type[ValueT], record_id: UUID) -> Stored[ValueT]:
        """Return one record.

        Args:
            kind: The dataclass of the business record.
            record_id: The ID that storage gave the record.

        Raises:
            RecordNotFoundError: If there is no such record.
        """
        ...

    def find(self, kind: type[ValueT], /, **fields: object) -> list[Stored[ValueT]]:
        """Return every record that has exactly these values, such as `find(User, username="jane")`.

        This is for a few records. A list that can grow long needs pages, and so its own port.

        Args:
            kind: The dataclass of the business record.
            **fields: The value of each field that must match. None finds the records without a
                value in an optional field. Without any field, all records of this kind match.

        Returns:
            The records in the order in which they were first saved. Those from the same moment
            are in the order of their IDs.

        Raises:
            TypeError: If the dataclass has no such field, or the field cannot have this value.
                This is a mistake in Lumara, which an empty list would hide.
        """
        ...


class WriteTransaction(ReadTransaction, Protocol):
    """Loads and saves records. All of its changes are saved together, or none of them."""

    def add(self, value: ValueT) -> Stored[ValueT]:
        """Save a new record with a new ID, version 1, and the current time.

        Args:
            value: The business record.

        Returns:
            The record as it is now stored.
        """
        ...

    def save(self, record: Stored[ValueT]) -> Stored[ValueT]:
        """Replace the value of an existing record.

        Args:
            record: The record that was loaded earlier, with a new `value`.

        Returns:
            The record as it is now stored, with the next version.

        Raises:
            StaleRecordError: If someone else saved the record after it was loaded.
            RecordNotFoundError: If the record does not exist anymore.
        """
        ...


class Storage(Protocol):
    """Opens transactions. Each one is used in a `with` block."""

    def read(self) -> AbstractContextManager[ReadTransaction]:
        """Open a transaction that cannot change anything."""
        ...

    def write(self) -> AbstractContextManager[WriteTransaction]:
        """Open a transaction that saves all of its changes at the end of the block.

        After any error in the block, none of its changes are saved.

        What the block has read is still true when it saves, also in records that it does not
        change. A rule can therefore depend on another record, such as the role of a user. If
        someone else changes that record first, this block either waits and reads the new value, or
        fails with a `StorageError`.
        """
        ...
