"""What every stored record has in common, and what can go wrong with one.

Business records such as a customer are plain frozen dataclasses. Only storage adds an ID, times,
and a version, so a record that was never saved cannot be confused with one that was.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Generic, TypeVar
from uuid import UUID

ValueT = TypeVar("ValueT")

NO_OFFSET = timedelta(0)


@dataclass(frozen=True)
class Stored(Generic[ValueT]):
    """A business record as it was when storage last returned it.

    To change a record, save a copy with a new `value` and everything else unchanged. Storage
    compares the version, and finds out whether someone else saved the record in between.

    Attributes:
        id: The same for as long as the record exists.
        value: The business record itself.
        created_at: When it was first saved, in UTC.
        updated_at: When it was last saved, in UTC.
        row_version: 1 after the first save, and one more after every later one.
    """

    id: UUID
    value: ValueT
    created_at: datetime
    updated_at: datetime
    row_version: int

    def __post_init__(self) -> None:
        """Refuse a version or time that storage can never return.

        Raises:
            ValueError: If the version is below 1, or a time is not in UTC.
        """
        if self.row_version < 1:
            raise ValueError("The version of a stored record starts at 1")
        for time in (self.created_at, self.updated_at):
            # The offset is None when the time has no time zone.
            if time.utcoffset() != NO_OFFSET:
                raise ValueError("The times of a stored record must be in UTC")


class StorageError(Exception):
    """Stored data cannot be read or saved.

    The message is shown to the user. It never contains a value from a record, because it can
    also end up on a console or in a support request.
    """


class RecordNotFoundError(StorageError):
    """A record with this ID does not exist."""

    def __init__(self, kind: type, record_id: UUID) -> None:
        """Remember which record was asked for, so that the log can name it.

        Args:
            kind: The dataclass of the business record.
            record_id: The ID that was not found.
        """
        super().__init__("Lumara cannot find this record. It may have been deleted.")
        self.kind = kind
        self.record_id = record_id


class StaleRecordError(StorageError):
    """Someone else saved the record first, and saving now would undo their change."""

    def __init__(self, kind: type, record_id: UUID) -> None:
        """Remember which record was changed, so that the log can name it.

        Args:
            kind: The dataclass of the business record.
            record_id: The ID of the record that was not saved.
        """
        super().__init__(
            "Someone else changed this record after you opened it, so your change was not saved. "
            "Open the record again to see the newest version."
        )
        self.kind = kind
        self.record_id = record_id
