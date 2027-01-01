"""Checks that a crash, a second window, or a damaged file never costs a saved record."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, closing
from pathlib import Path

import pytest
from sqlalchemy import Connection
from sqlalchemy.exc import OperationalError

from lumara.adapters.database import connection as connection_module
from lumara.adapters.database.connection import Access, Database
from lumara.engine.records import StorageError

PRIVATE = "Jane Example"
# Starting Python takes well under a second. This leaves room for a busy CI machine.
LAUNCH_TIMEOUT_SECONDS = 30
# SQLite stores its data in pages of this size.
PAGE_SIZE = 4096


@pytest.fixture(name="path")
def path_fixture(tmp_path: Path) -> Path:
    """Return a file name with characters that mean something else in an address."""
    return tmp_path / "Büro #1 %20.db"


@pytest.fixture(name="database")
def database_fixture(path: Path) -> Iterator[Database]:
    """Yield a database with one customer, and close it afterwards."""
    database = Database(path)
    with database.write() as connection:
        connection.exec_driver_sql("CREATE TABLE customer (name TEXT PRIMARY KEY, visits INTEGER)")
        connection.exec_driver_sql("INSERT INTO customer VALUES (?, 0)", (PRIVATE,))
    yield database
    database.close()


@pytest.fixture(name="second_window")
def second_window_fixture(database: Database, path: Path) -> Iterator[Database]:
    """Yield another window that uses the same file."""
    window = Database(path)
    yield window
    window.close()


@pytest.fixture(name="impatient")
def impatient_fixture(monkeypatch: pytest.MonkeyPatch) -> float:
    """Shorten the wait for another window, and return the new limit in seconds."""
    limit = 0.2
    monkeypatch.setattr(connection_module, "BUSY_WAIT_SECONDS", limit)
    return limit


def visits(connection: Connection) -> int:
    """Return the number of visits of the customer."""
    return int(connection.exec_driver_sql("SELECT visits FROM customer").scalar_one())


def add_visit(connection: Connection) -> None:
    """Read the number of visits and save one more, as a form does."""
    connection.exec_driver_sql("UPDATE customer SET visits = ?", (visits(connection) + 1,))


def files_beside(path: Path) -> list[str]:
    """Return the names of all files in the folder of the database."""
    return sorted(file.name for file in path.parent.iterdir())


# --- Transactions --------------------------------------------------------------------------


def test_nothing_is_opened_before_the_first_use(path: Path) -> None:
    """Creating the object does not create the file."""
    database = Database(path)
    database.close()
    assert files_beside(path) == []


def test_failed_write_leaves_nothing_behind(database: Database) -> None:
    """The error reaches the caller unchanged, and even a new table is gone."""
    problem = ValueError("Stop")
    with pytest.raises(ValueError, match="Stop") as raised, database.write() as connection:
        add_visit(connection)
        connection.exec_driver_sql("CREATE TABLE half_finished (id TEXT)")
        raise problem
    assert raised.value is problem
    with database.read() as connection:
        assert visits(connection) == 0
        tables = connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")
        assert tables.scalars().all() == ["customer"]


def test_link_to_a_missing_record_is_refused(database: Database) -> None:
    """SQLite checks links only when it is told to, and for each connection."""
    with database.write() as connection:
        connection.exec_driver_sql("CREATE TABLE note (customer TEXT REFERENCES customer (name))")
    with pytest.raises(StorageError), database.write() as connection:
        connection.exec_driver_sql("INSERT INTO note VALUES ('nobody')")


@pytest.mark.parametrize(("access", "links"), [(Access.RECORDS, 1), (Access.UPGRADE, 0)])
def test_every_connection_has_the_safe_settings(
    access: Access, links: int, database: Database, path: Path
) -> None:
    """A power cut cannot be tested, so this checks the setting that protects against it."""
    second_window = Database(path, access)
    with closing(second_window), database.read(), second_window.read() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        # 2 is the number of FULL.
        assert connection.exec_driver_sql("PRAGMA synchronous").scalar() == 2
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == links
        # None means that Python starts no transactions by itself.
        driver = connection.connection.driver_connection
        assert isinstance(driver, sqlite3.Connection)
        assert driver.isolation_level is None


def test_look_changes_nothing(path: Path) -> None:
    """The file could belong to another program, which may not expect another journal mode."""
    with closing(sqlite3.connect(path)) as other, other:
        other.execute("CREATE TABLE customer (visits INTEGER)")
        other.execute("INSERT INTO customer VALUES (7)")
    before = path.read_bytes()
    with closing(Database(path, Access.LOOK)) as file, file.read() as connection:
        assert visits(connection) == 7
    assert path.read_bytes() == before
    assert files_beside(path) == [path.name]


# --- Several windows -----------------------------------------------------------------------


def test_open_read_does_not_block_a_save(
    database: Database, second_window: Database, impatient: float
) -> None:
    """The reader keeps its view from the start, and the next read sees the change."""
    with database.read() as reader:
        assert visits(reader) == 0
        with second_window.write() as writer:
            add_visit(writer)
        assert visits(reader) == 0
    with database.read() as reader:
        assert visits(reader) == 1


def test_no_save_is_lost_between_windows(database: Database, second_window: Database) -> None:
    """Each window reads the newest number before it saves the next one."""
    count, problems = 40, []

    def visit_often(window: Database) -> None:
        """Save many changes, each one based on the number before it."""
        try:
            for _ in range(count):
                with window.write() as connection:
                    add_visit(connection)
        except StorageError as error:
            problems.append(error)

    # Two threads share each window, because background work uses the same connections.
    windows = (database, second_window, database, second_window)
    threads = [threading.Thread(target=visit_often, args=(window,)) for window in windows]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    with database.read() as connection:
        assert visits(connection) == count * len(windows)


def test_busy_database_is_reported_after_a_wait(path: Path, impatient: float) -> None:
    """Lumara waits for its turn, but not forever."""
    first, second = Database(path), Database(path)
    with closing(first), closing(second):
        with first.write():
            start = time.monotonic()
            with pytest.raises(StorageError, match="Another Lumara window"), second.write():
                pytest.fail("Two windows can save at the same time")
            assert time.monotonic() - start >= impatient
        # The refused window works again afterwards.
        with second.write() as connection:
            connection.exec_driver_sql("CREATE TABLE later (id TEXT)")


def test_start_waits_for_a_window_that_creates_the_file(path: Path) -> None:
    """SQLite refuses at once in this case, without its usual wait."""
    other = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    database = Database(path)
    with closing(other), closing(database):
        other.execute("BEGIN IMMEDIATE")
        other.execute("CREATE TABLE customer (visits INTEGER)")
        other.execute("INSERT INTO customer VALUES (7)")
        timer = threading.Timer(0.2, other.execute, ("COMMIT",))
        timer.start()
        with database.read() as connection:
            assert visits(connection) == 7
        timer.join()


def test_start_does_not_wait_forever(path: Path, impatient: float) -> None:
    """A window that keeps the new file busy is reported."""
    other, database = sqlite3.connect(path, isolation_level=None), Database(path)
    with closing(other), closing(database):
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(StorageError, match="Another Lumara window"), database.read():
            pytest.fail("Opened a busy file")


START_TOGETHER = """
import sys, time
from pathlib import Path
from lumara.adapters.database.connection import Database

database = Database(Path(sys.argv[1]))
# All processes wait for the same moment, because Python starts at a different speed in each.
time.sleep(max(0.0, float(sys.argv[2]) - time.time()))
with database.write() as connection:
    connection.exec_driver_sql("CREATE TABLE IF NOT EXISTS start (id INTEGER)")
    connection.exec_driver_sql("INSERT INTO start VALUES (1)")
database.close()
"""


def test_windows_that_start_together(path: Path) -> None:
    """Several real processes create the same new database at the same moment."""
    command = [sys.executable, "-c", START_TOGETHER, str(path), str(time.time() + 2)]
    windows = [
        subprocess.Popen(command, stderr=subprocess.PIPE, encoding="utf-8") for _ in range(4)
    ]
    output = [window.communicate(timeout=LAUNCH_TIMEOUT_SECONDS)[1] for window in windows]
    assert output == [""] * len(windows)
    with closing(sqlite3.connect(path)) as check:
        assert check.execute("SELECT count(*) FROM start").fetchone() == (len(windows),)


# --- Crashes and closing -------------------------------------------------------------------

CRASH = """
import os, sys
from pathlib import Path
from lumara.adapters.database.connection import Database

database = Database(Path(sys.argv[1]))
with database.write() as connection:
    connection.exec_driver_sql("UPDATE customer SET visits = 5")
with database.write() as connection:
    connection.exec_driver_sql("UPDATE customer SET visits = 6")
    # Ends the process at once, like the Task Manager does.
    os._exit(3)
"""


def test_forced_end_keeps_finished_saves_only(database: Database, path: Path) -> None:
    """What was saved is there, and the change that was in progress is not."""
    command = [sys.executable, "-c", CRASH, str(path)]
    result = subprocess.run(command, timeout=LAUNCH_TIMEOUT_SECONDS, check=False)
    assert result.returncode == 3
    with database.read() as connection:
        assert visits(connection) == 5


def test_close_releases_the_file(database: Database, path: Path) -> None:
    """Only the database itself stays, and Windows can delete it."""
    assert len(files_beside(path)) == 3
    database.close()
    assert files_beside(path) == [path.name]
    path.unlink()


# --- Files that cannot be used -------------------------------------------------------------


def write_other_file(path: Path) -> None:
    """Create a file that is not a database."""
    path.write_bytes(b"This is not a database. " * PAGE_SIZE)


def damage_a_page(path: Path) -> None:
    """Create a real database and overwrite the part that holds a table."""
    database = Database(path)
    with database.write() as connection:
        connection.exec_driver_sql("CREATE TABLE customer (visits INTEGER)")
        connection.exec_driver_sql("INSERT INTO customer VALUES (7)")
    database.close()
    content = path.read_bytes()
    # The first page lists the tables, and the second one holds the customer.
    assert len(content) == 2 * PAGE_SIZE
    path.write_bytes(content[:PAGE_SIZE] + b"\xff" * PAGE_SIZE)


@pytest.mark.parametrize("damage", [write_other_file, damage_a_page])
@pytest.mark.parametrize("use", [Database.read, Database.write])
def test_damaged_file_is_reported_and_kept(
    damage: Callable[[Path], None],
    use: Callable[[Database], AbstractContextManager[Connection]],
    path: Path,
) -> None:
    """Someone may still be able to rescue records from it."""
    damage(path)
    before = path.read_bytes()
    database = Database(path)
    with pytest.raises(StorageError, match="is damaged or") as raised, use(database) as connection:
        visits(connection)
    assert str(path) in str(raised.value)
    database.close()
    assert path.read_bytes() == before
    assert files_beside(path) == [path.name]
    # Windows refuses this while the file is still open.
    path.unlink()


def make_folder(path: Path) -> Path:
    """Put a folder where the file should be."""
    path.mkdir()
    return path


def protect_file(path: Path) -> Path:
    """Create an empty file that Windows does not let anyone change."""
    path.touch()
    path.chmod(0o444)
    return path


@pytest.mark.parametrize(
    ("prepare", "reason"),
    [
        (make_folder, "unable to open database file"),
        (lambda path: path / "missing" / "lumara.db", "unable to open database file"),
        (protect_file, "attempt to write a readonly database"),
    ],
    ids=["folder", "missing-folder", "write-protected"],
)
def test_unusable_place_is_reported(
    prepare: Callable[[Path], Path], reason: str, path: Path
) -> None:
    """The message names the file and the reason, without the wait for a busy file."""
    place = prepare(path)
    database = Database(place)
    start = time.monotonic()
    with pytest.raises(StorageError) as raised, database.write():
        pytest.fail("Opened")
    assert time.monotonic() - start < connection_module.BUSY_WAIT_SECONDS
    database.close()
    message = f"Lumara cannot use the database {place}. SQLite reported: {reason}."
    assert str(raised.value) == message
    if path.is_file():
        path.chmod(0o666)


def fill_disk(connection: Connection) -> None:
    """Cause the same error as a full disk, with the help of a size limit."""
    connection.exec_driver_sql("PRAGMA max_page_count = 1")
    connection.exec_driver_sql("INSERT INTO customer VALUES (?, 0)", ("x" * 10 * PAGE_SIZE,))


def test_full_disk_is_reported_and_undone(database: Database) -> None:
    """The user can free some space and try again."""
    full = pytest.raises(StorageError, match="SQLite reported: database or disk is full")
    with full, database.write() as connection:
        add_visit(connection)
        fill_disk(connection)
    with database.read() as connection:
        assert visits(connection) == 0


@pytest.mark.parametrize("goes_on", [True, False])
def test_lost_transaction_is_never_saved_in_part(goes_on: bool, database: Database) -> None:
    """SQLite has already undone the first change, so the block must not seem to succeed."""
    unsaved = pytest.raises(StorageError, match="did not save any change")
    with unsaved, database.write() as connection:
        add_visit(connection)
        with pytest.raises(OperationalError):
            fill_disk(connection)
        if goes_on:
            connection.exec_driver_sql("INSERT INTO customer VALUES ('Second', 0)")
    with database.write() as connection:
        rows = connection.exec_driver_sql("SELECT name, visits FROM customer")
        assert [tuple(row) for row in rows] == [(PRIVATE, 0)]


def test_drive_without_safe_sharing_is_refused() -> None:
    """A database in memory also does not support the mode, and needs no special drive."""
    database = Database(Path(":memory:"))
    with pytest.raises(StorageError, match="does not support safe sharing"), database.read():
        pytest.fail("Opened")
    database.close()


# --- Messages ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO customer VALUES (?, 0)",
        "INSERT INTO missing VALUES (?)",
        "SELECT abs(?, 1)",
    ],
    ids=["duplicate", "missing-table", "wrong-use"],
)
def test_error_contains_no_saved_value(statement: str, database: Database) -> None:
    """Python prints the original error below the new one, so both are checked."""
    with pytest.raises(StorageError) as raised, database.write() as connection:
        connection.exec_driver_sql(statement, (PRIVATE,))
    assert str(raised.value) == "Lumara could not finish this step, and did not save any change."
    shown = "".join(traceback.format_exception(raised.value))
    assert "sqlalchemy.exc." in shown
    assert PRIVATE not in shown
