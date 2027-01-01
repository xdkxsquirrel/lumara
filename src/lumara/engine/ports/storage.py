"""How services save and load business records, whichever database holds them.

Every problem is reported as a `StorageError`. Lists and searches have their own ports.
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
        """
        ...
