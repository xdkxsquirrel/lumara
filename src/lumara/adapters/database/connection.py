"""Opens Lumara's SQLite database so that a crash or a second window cannot damage the records.

Several Lumara windows can use the same file. SQLite's default settings lose changes or fail in
that case, so every setting here was chosen for a problem that a test reproduces.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from enum import Enum
from pathlib import Path

from sqlalchemy import URL, Connection, Engine, ExceptionContext, create_engine, event
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from lumara.engine.records import StorageError

# Saving takes a fraction of a second, so a longer wait means that something is wrong. A person
# would also think by then that Lumara has stopped.
BUSY_WAIT_SECONDS = 5.0
# Short compared to the longest wait, so that a start is hardly delayed.
BUSY_RETRY_SECONDS = 0.01

# Marks a connection that will save something.
WRITE_OPTION = "lumara_write"

BUSY_CODES = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED})
DAMAGED_CODES = frozenset({sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT})
# Problems with the file, the folder, or the disk. SQLite describes them in fixed sentences.
FILE_CODES = frozenset(
    {
        sqlite3.SQLITE_CANTOPEN,
        sqlite3.SQLITE_READONLY,
        sqlite3.SQLITE_PERM,
        sqlite3.SQLITE_IOERR,
        sqlite3.SQLITE_FULL,
    }
)


class Access(Enum):
    """What a database is opened for."""

    # Load and save records.
    RECORDS = "records"
    # Change tables. SQLite does not check links, because it would delete every linked record when
    # a table is replaced by a new version of itself.
    UPGRADE = "upgrade"
    # Find out what the file is. Nothing in it changes, not even the journal mode, because it could
    # belong to another program.
    LOOK = "look"


class Database:
    """Gives connections to one SQLite file, each inside a transaction.

    Background threads may use it at the same time.
    """

    def __init__(self, path: Path, access: Access = Access.RECORDS) -> None:
        """Remember the file without opening it.

        Args:
            path: The database file. SQLite creates it when it is first used, but not its folder.
            access: What the connections are used for.
        """
        self._path = path
        self._reader = create_engine(
            # The URL only tells SQLAlchemy that this is a file. `creator` opens it.
            URL.create("sqlite", database=str(path)),
            creator=lambda: _open_connection(path, access),
            # Error messages would otherwise repeat the saved values, such as a customer's name.
            hide_parameters=True,
        )
        event.listen(self._reader, "begin", _begin)
        event.listen(self._reader, "handle_error", _stop_after_lost_transaction)
        self._writer = self._reader.execution_options(**{WRITE_OPTION: True})

    @contextmanager
    def read(self) -> Iterator[Connection]:
        """Give a connection that sees the records as they all are now.

        It does not stop anyone from saving, and does not see what they save.

        Raises:
            StorageError: If the database cannot be opened or read.
        """
        with self._transaction(self._reader) as connection:
            yield connection

    @contextmanager
    def write(self) -> Iterator[Connection]:
        """Give a connection that saves all of its changes at the end of the block.

        Other windows wait until then. When an error ends the block, nothing is saved.

        Raises:
            StorageError: If the database cannot be opened or a change cannot be saved.
        """
        with self._transaction(self._writer) as connection:
            yield connection

    def close(self) -> None:
        """Close the file. SQLite then also removes its two helper files."""
        self._reader.dispose()

    @contextmanager
    def _transaction(self, engine: Engine) -> Iterator[Connection]:
        """Run one transaction, and describe any database problem in plain words."""
        try:
            with engine.begin() as connection:
                yield connection
        except SQLAlchemyError as error:
            raise StorageError(_describe(error, self._path)) from error


def _open_connection(path: Path, access: Access) -> sqlite3.Connection:
    """Open the file with settings that protect the records.

    Raises:
        sqlite3.Error: If SQLite refuses to open the file.
        StorageError: If the file is in a place where several windows cannot share it.
    """
    connection = sqlite3.connect(
        path,
        timeout=BUSY_WAIT_SECONDS,
        # `_begin` starts every transaction. Python would start one only before it changes a row,
        # so that a table from a failed transaction stays behind.
        isolation_level=None,
        # SQLAlchemy lends a connection to one thread at a time, but not always to the same one.
        check_same_thread=False,
    )
    if access is Access.LOOK:
        return connection
    try:
        _share_between_windows(connection, path)
        # SQLite ignores this setting inside a transaction, so it is made here.
        links = "OFF" if access is Access.UPGRADE else "ON"
        connection.execute(f"PRAGMA foreign_keys = {links}")
        # Wait for the disk after every save, so that a power cut cannot undo it.
        connection.execute("PRAGMA synchronous = FULL")
    except BaseException:
        # Windows cannot move or replace a damaged file that is still open.
        connection.close()
        raise
    return connection


def _share_between_windows(connection: sqlite3.Connection, path: Path) -> None:
    """Turn on the journal mode in which reading and saving do not block each other.

    Raises:
        sqlite3.OperationalError: If other windows keep the file busy for too long.
        StorageError: If the drive does not support this mode.
    """
    give_up = time.monotonic() + BUSY_WAIT_SECONDS
    while True:
        try:
            mode = connection.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            break
        except sqlite3.OperationalError as error:
            # SQLite does not always wait by itself here, for example when two windows create
            # the file together.
            if _primary_code(error) not in BUSY_CODES or time.monotonic() > give_up:
                raise
        time.sleep(BUSY_RETRY_SECONDS)
    if mode != "wal":
        raise StorageError(
            f"Lumara cannot use the database {path}, because its drive does not support safe "
            "sharing between windows. Keep the data folder on a drive inside this computer."
        )


def _begin(connection: Connection) -> None:
    """Start a transaction.

    A transaction that only later turns out to save something fails at once when another window
    has saved in the meantime. So one that will save takes its turn right at the start.
    """
    writes = connection.get_execution_options().get(WRITE_OPTION, False)
    connection.exec_driver_sql("BEGIN IMMEDIATE" if writes else "BEGIN")


def _stop_after_lost_transaction(context: ExceptionContext) -> None:
    """Refuse everything else in a transaction that SQLite has ended by itself.

    SQLite undoes the whole transaction after some errors, such as a full disk. If the caller
    handles the error and goes on, later changes would be saved without the earlier ones.
    """
    if context.connection is None:
        # The file could not be opened, so there is no transaction.
        return
    driver = context.connection.connection.driver_connection
    if isinstance(driver, sqlite3.Connection) and not driver.in_transaction:
        # SQLAlchemy refuses to use or commit a transaction whose connection was lost.
        context.is_disconnect = True


def _primary_code(error: BaseException | None) -> int | None:
    """Return the main SQLite error code, or None when SQLite did not cause the error."""
    code = getattr(error, "sqlite_errorcode", None)
    # The lowest eight bits hold the main code. The others only add detail.
    return None if code is None else code & 0xFF


def _describe(error: SQLAlchemyError, path: Path) -> str:
    """Return a message for the user that contains no saved value."""
    cause = error.orig if isinstance(error, DBAPIError) else None
    code = _primary_code(cause)
    if code in BUSY_CODES:
        return "Another Lumara window is saving. Wait a moment, and try again."
    if code in DAMAGED_CODES:
        return (
            f"The database {path} is damaged or does not belong to Lumara. "
            "Lumara did not change it."
        )
    if code in FILE_CODES:
        return f"Lumara cannot use the database {path}. SQLite reported: {cause}."
    return "Lumara could not finish this step, and did not save any change."
