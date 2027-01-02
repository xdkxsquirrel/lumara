"""Checks that an upgrade keeps every record, and that a failed one changes nothing at all."""

from __future__ import annotations

import ast
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Column, Connection, ForeignKey, Integer, MetaData, Text, insert, select

from database_checks import describe_schema, find_schema_differences
from fakes import START, FixedClock
from lumara.adapters.database import connection as connection_module
from lumara.adapters.database import upgrades as upgrades_module
from lumara.adapters.database.columns import UuidText, record_table
from lumara.adapters.database.connection import Database
from lumara.adapters.database.tables import NAMING_RULE
from lumara.adapters.database.upgrades import (
    FINISHED_UPGRADES,
    UPGRADES,
    Upgrade,
    UpgradeResult,
    upgrade_database,
)
from lumara.engine.records import StorageError

# Starting Python takes well under a second. This leaves room for a busy CI machine.
LAUNCH_TIMEOUT_SECONDS = 30

# --- Made-up upgrades ----------------------------------------------------------------------

STANDARD_SQL = """
    id TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    row_version INTEGER NOT NULL,"""

# The first version kept the number of visits as text.
PERSON_SQL = f"""CREATE TABLE person ({STANDARD_SQL}
    name TEXT NOT NULL, visits TEXT,
    CONSTRAINT pk_person PRIMARY KEY (id),
    CONSTRAINT ck_person_row_version CHECK (row_version >= 1)) STRICT"""

NOTE_SQL = f"""CREATE TABLE note ({STANDARD_SQL}
    person_id TEXT NOT NULL, body TEXT,
    CONSTRAINT pk_note PRIMARY KEY (id),
    CONSTRAINT ck_note_row_version CHECK (row_version >= 1),
    CONSTRAINT uq_note_body UNIQUE (body),
    CONSTRAINT fk_note_person_id FOREIGN KEY (person_id) REFERENCES person (id)
        ON DELETE CASCADE) STRICT"""

NEW_PERSON_SQL = f"""CREATE TABLE new_person ({STANDARD_SQL}
    name TEXT NOT NULL, visits INTEGER, phone TEXT,
    CONSTRAINT pk_person PRIMARY KEY (id),
    CONSTRAINT ck_person_row_version CHECK (row_version >= 1)) STRICT"""


def sql_steps(*statements: str) -> Callable[[Connection], None]:
    """Return the work of an upgrade that runs some statements."""

    def apply(connection: Connection) -> None:
        """Run them in order."""
        for statement in statements:
            connection.exec_driver_sql(statement)

    return apply


STEPS = (
    Upgrade(
        1,
        "add people and notes",
        sql_steps(PERSON_SQL, NOTE_SQL, "CREATE INDEX ix_note_person_id ON note (person_id)"),
    ),
    Upgrade(2, "add phone", sql_steps("ALTER TABLE person ADD COLUMN phone TEXT")),
    Upgrade(
        3,
        "store visits as a number",
        # SQLite cannot change the type of a column, so the table is replaced.
        sql_steps(
            NEW_PERSON_SQL,
            "INSERT INTO new_person SELECT id, created_at, updated_at, row_version, name, "
            "CAST(visits AS INTEGER), phone FROM person",
            "DROP TABLE person",
            "ALTER TABLE new_person RENAME TO person",
        ),
    ),
)

# What the tables look like after all upgrades.
TABLES = MetaData(naming_convention=NAMING_RULE)
PERSON = record_table(
    "person",
    TABLES,
    Column("name", Text, nullable=False),
    Column("phone", Text),
    Column("visits", Integer),
)
NOTE = record_table(
    "note",
    TABLES,
    Column(
        "person_id",
        UuidText,
        ForeignKey("person.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("body", Text, unique=True),
)


@pytest.fixture(name="path")
def path_fixture(tmp_path: Path) -> Path:
    """Return the file of a database that does not exist yet."""
    return tmp_path / "lumara.db"


@pytest.fixture(name="old_path")
def old_path_fixture(path: Path) -> Path:
    """Return a database from the first version, with three people and their notes."""
    assert upgrade(path, STEPS[:1]) == UpgradeResult(0, 1, created=True)
    standard = f"'{START:%Y-%m-%dT%H:%M:%S.%f}Z', '{START:%Y-%m-%dT%H:%M:%S.%f}Z', 4"
    people = [("Zoë 🌵", "12"), ("O'Brien", "0"), ("No visits", None)]
    with closing(Database(path)) as database, database.write() as connection:
        for number, (name, visits) in enumerate(people):
            person_id = str(UUID(int=number))
            connection.exec_driver_sql(
                f"INSERT INTO person VALUES (?, {standard}, ?, ?)", (person_id, name, visits)
            )
            for note in range(number + 1):
                values = (str(UUID(int=100 * number + note)), person_id, f"{name} {note}")
                connection.exec_driver_sql(f"INSERT INTO note VALUES (?, {standard}, ?, ?)", values)
    return path


def upgrade(path: Path, upgrades: Sequence[Upgrade]) -> UpgradeResult:
    """Upgrade a database at a fixed time."""
    return upgrade_database(path, upgrades, FixedClock())


def rows(path: Path, statement: str) -> list[tuple[object, ...]]:
    """Return what the file itself holds, without any conversion."""
    with closing(Database(path)) as database, database.read() as connection:
        return [tuple(row) for row in connection.exec_driver_sql(statement)]


def files_beside(path: Path) -> list[str]:
    """Return the names of all files in the folder of the database."""
    return sorted(file.name for file in path.parent.iterdir())


# --- Upgrades that work --------------------------------------------------------------------


@pytest.mark.parametrize("prepare", [lambda path: None, Path.touch], ids=["missing", "empty"])
def test_new_database_gets_every_upgrade(prepare: Callable[[Path], None], path: Path) -> None:
    """Each finished upgrade is recorded with its name and time."""
    prepare(path)
    assert upgrade(path, STEPS) == UpgradeResult(0, 3, created=True)
    with closing(Database(path)) as database, database.read() as connection:
        found = connection.execute(select(FINISHED_UPGRADES)).all()
    assert [tuple(row) for row in found] == [(step.number, step.name, START) for step in STEPS]


def test_database_without_any_upgrade_is_marked(path: Path) -> None:
    """Lumara recognizes the file later, even before the first table exists."""
    assert upgrade(path, ()) == UpgradeResult(0, 0, created=True)
    assert upgrade(path, ()) == UpgradeResult(0, 0)
    assert rows(path, "SELECT name FROM sqlite_master") == [("schema_upgrades",)]
    assert upgrade(path, STEPS[:1]) == UpgradeResult(0, 1)


def test_old_records_survive_an_upgrade(old_path: Path) -> None:
    """A rebuilt table keeps its records, and the records linked to them."""
    people = rows(old_path, "SELECT id, created_at, updated_at, row_version, name FROM person")
    notes = rows(old_path, "SELECT * FROM note")
    assert (len(people), len(notes)) == (3, 6)
    later = FixedClock(START + timedelta(days=30))
    assert upgrade_database(old_path, STEPS, later) == UpgradeResult(1, 3)
    after = rows(old_path, "SELECT id, created_at, updated_at, row_version, name FROM person")
    assert after == people
    assert rows(old_path, "SELECT * FROM note") == notes
    assert rows(old_path, "SELECT visits, phone FROM person") == [
        (12, None),
        (0, None),
        (None, None),
    ]
    finished = rows(old_path, "SELECT number, finished_at FROM schema_upgrades")
    assert [number for number, _ in finished] == [1, 2, 3]
    assert finished[0][1] != finished[1][1] == finished[2][1]


def test_links_work_after_an_upgrade(old_path: Path) -> None:
    """The check is off only during the upgrade, and the links point to the new table."""
    upgrade(old_path, STEPS)
    note = {"id": UUID(int=999), "created_at": START, "updated_at": START, "row_version": 1}
    with closing(Database(old_path)) as database:
        with pytest.raises(StorageError), database.write() as connection:
            connection.execute(insert(NOTE).values(**note, person_id=UUID(int=77)))
        with database.write() as connection:
            connection.execute(insert(NOTE).values(**note, person_id=UUID(int=0)))


def test_finished_database_is_not_touched(old_path: Path) -> None:
    """Most starts have nothing to do, and do not wait for a window that is saving."""
    before = old_path.read_bytes()
    assert upgrade(old_path, STEPS[:1]) == UpgradeResult(1, 1)
    assert old_path.read_bytes() == before
    assert files_beside(old_path) == [old_path.name]
    with closing(Database(old_path)) as other_window, other_window.write():
        start = time.monotonic()
        assert upgrade(old_path, STEPS[:1]) == UpgradeResult(1, 1)
        assert time.monotonic() - start < connection_module.BUSY_WAIT_SECONDS


# --- Lumara's own upgrades -----------------------------------------------------------------

# The name of each released upgrade, and what it adds. An entry never changes, because databases
# out there have already run the upgrade, and would miss a correction. Add a new upgrade instead.
RELEASED = {
    "add users": {
        "users: column id TEXT required",
        "users: column created_at TEXT required",
        "users: column updated_at TEXT required",
        "users: column row_version INTEGER required",
        "users: column username TEXT required",
        "users: column full_name TEXT required",
        "users: column role TEXT required",
        "users: column password_hash TEXT required",
        "users: column must_change_password INTEGER required",
        "users: column is_active INTEGER required",
        "users: key pk_users (id)",
        "users: unique uq_users_username (username)",
        "users: rule ck_users_row_version row_version >= 1",
        "users: strict",
    }
}


def test_released_upgrade_never_changes(path: Path) -> None:
    """Each one is applied to a database of the version before it."""
    upgrade(path, ())
    # A database with another name in its history is refused.
    assert [step.name for step in UPGRADES] == list(RELEASED)
    for number, added in enumerate(RELEASED.values(), start=1):
        before = describe_schema(path)
        assert upgrade(path, UPGRADES[:number]) == UpgradeResult(number - 1, number)
        assert describe_schema(path) - before == added


def test_database_of_an_earlier_lumara_keeps_its_history(path: Path) -> None:
    """Only the new entries get the time of the new start."""
    first, later = FixedClock(), FixedClock(START + timedelta(days=30))
    upgrade_database(path, UPGRADES[:-1], first)
    before = rows(path, "SELECT * FROM schema_upgrades")
    upgrade_database(path, UPGRADES, later)
    after = rows(path, "SELECT * FROM schema_upgrades")
    assert after[:-1] == before
    assert after[-1] == (len(UPGRADES), UPGRADES[-1].name, "2026-07-31T18:30:15.123456Z")
    assert rows(path, "SELECT * FROM users") == []


# --- Databases that are refused ------------------------------------------------------------


def refuse(path: Path, upgrades: Sequence[Upgrade], message: str) -> None:
    """Check that an upgrade is refused and that not a single byte changes."""
    before = path.read_bytes()
    with pytest.raises(StorageError, match=message) as raised:
        upgrade(path, upgrades)
    assert path.read_bytes() == before
    assert files_beside(path) == [path.name]
    assert str(path) in str(raised.value)


def test_newer_database_is_refused(old_path: Path) -> None:
    """This version does not know what the newer one stores, and could damage it."""
    upgrade(old_path, STEPS)
    refuse(old_path, STEPS[:2], "newer version of Lumara")
    refuse(old_path, (), "newer version of Lumara")


def test_other_upgrade_history_is_refused(old_path: Path) -> None:
    """The same number with another name means that the tables are different."""
    other = Upgrade(1, "add something else", sql_steps())
    refuse(old_path, (other, *STEPS[1:]), "does not fit this version")
    # Its history also has to be checked when it is newer.
    upgrade(old_path, STEPS)
    refuse(old_path, (other,), "does not fit this version")


@pytest.mark.parametrize(
    "damage",
    [
        "DELETE FROM schema_upgrades WHERE number = 1",
        "UPDATE schema_upgrades SET number = 3 WHERE number = 2",
    ],
    ids=["missing", "other-number"],
)
def test_damaged_history_is_refused(damage: str, old_path: Path) -> None:
    """The count of finished upgrades, or their names alone, would hide it."""
    upgrade(old_path, STEPS[:2])
    with closing(Database(old_path)) as database, database.write() as connection:
        connection.exec_driver_sql(damage)
    refuse(old_path, STEPS, "does not fit this version")


def test_database_of_another_program_is_refused(path: Path) -> None:
    """Even its journal mode stays, so the other program can still use it."""
    with closing(sqlite3.connect(path)) as other, other:
        other.execute("CREATE TABLE recipe (name TEXT)")
        other.execute("INSERT INTO recipe VALUES ('Soup')")
    refuse(path, STEPS, "does not belong to Lumara")


# --- Upgrades that fail --------------------------------------------------------------------


def stop(connection: Connection) -> None:
    """Fail like an upgrade with a mistake in it."""
    raise ZeroDivisionError("A mistake")


FAILING_STEPS = [
    (stop, ZeroDivisionError, "A mistake"),
    (sql_steps("CREATE TABLE half_finished (id TEXT)", "No SQL"), StorageError, "did not save"),
    (sql_steps("DELETE FROM person"), StorageError, "would have lost their link"),
]


@pytest.mark.parametrize(
    ("apply", "error_type", "message"), FAILING_STEPS, ids=["mistake", "bad-sql", "broken-link"]
)
def test_failed_upgrade_changes_nothing(
    apply: Callable[[Connection], None],
    error_type: type[Exception],
    message: str,
    old_path: Path,
) -> None:
    """The steps before the failed one are undone too, so the old version still works."""
    before = old_path.read_bytes()
    with pytest.raises(error_type, match=message):
        upgrade(old_path, (*STEPS, Upgrade(4, "fail", apply)))
    assert old_path.read_bytes() == before
    assert files_beside(old_path) == [old_path.name]
    assert upgrade(old_path, STEPS[:1]) == UpgradeResult(1, 1)
    assert upgrade(old_path, STEPS) == UpgradeResult(1, 3)


def test_failed_first_upgrade_can_be_repeated(path: Path) -> None:
    """The file exists afterwards, but it still counts as new."""
    with pytest.raises(ZeroDivisionError):
        upgrade(path, (STEPS[0], Upgrade(2, "fail", stop)))
    assert rows(path, "SELECT name FROM sqlite_master") == []
    assert upgrade(path, STEPS) == UpgradeResult(0, 3, created=True)


@pytest.mark.parametrize("numbers", [[2], [0, 1], [1, 3], [1, 1], [2, 1]], ids=str)
def test_wrong_numbers_are_refused(numbers: list[int], path: Path) -> None:
    """A skipped or repeated number is a mistake in Lumara, and no file is created."""
    with pytest.raises(ValueError, match="numbered from 1 without gaps"):
        upgrade(path, [Upgrade(number, "step", sql_steps()) for number in numbers])
    assert files_beside(path) == []


# --- Several windows -----------------------------------------------------------------------


def test_window_that_waited_finds_the_upgrade_finished(old_path: Path) -> None:
    """It looked at the database before the other window was done, so it has to look again."""
    started, go_on = threading.Event(), threading.Event()

    def wait(connection: Connection) -> None:
        """Keep the database busy until the test goes on."""
        started.set()
        assert go_on.wait(LAUNCH_TIMEOUT_SECONDS)

    slow = (STEPS[0], Upgrade(2, "add phone", wait))
    results: dict[str, UpgradeResult] = {}

    def run(window: str) -> None:
        """Upgrade the database and keep the result."""
        results[window] = upgrade(old_path, slow)

    first, second = (threading.Thread(target=run, args=(name,)) for name in ("first", "second"))
    first.start()
    assert started.wait(LAUNCH_TIMEOUT_SECONDS)
    second.start()
    # Long enough for the second window to look at the file and to start waiting.
    second.join(0.3)
    assert second.is_alive()
    go_on.set()
    first.join()
    second.join()
    assert results == {"first": UpgradeResult(1, 2), "second": UpgradeResult(2, 2)}


UPGRADE_TOGETHER = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[3])
from test_database_upgrades import STEPS, upgrade

# All processes wait for the same moment, because Python starts at a different speed in each.
time.sleep(max(0.0, float(sys.argv[2]) - time.time()))
result = upgrade(Path(sys.argv[1]), STEPS)
print(result.before, result.after)
"""


def test_processes_that_start_together(old_path: Path) -> None:
    """One of them upgrades the file, and all of them can use it."""
    notes = rows(old_path, "SELECT * FROM note")
    arguments = [str(old_path), str(time.time() + 2.5), str(Path(__file__).parent)]
    command = [sys.executable, "-c", UPGRADE_TOGETHER, *arguments]
    pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "encoding": "utf-8"}
    windows = [subprocess.Popen(command, **pipes) for _ in range(4)]
    output = [window.communicate(timeout=LAUNCH_TIMEOUT_SECONDS) for window in windows]
    # A program that Windows has ended says nothing, so its number is the only hint.
    assert [window.returncode for window in windows] == [0] * 4, output
    assert sorted(output) == [("1 3\n", ""), ("3 3\n", ""), ("3 3\n", ""), ("3 3\n", "")]
    assert rows(old_path, "SELECT * FROM note") == notes


# --- Upgrades and table definitions --------------------------------------------------------


def test_upgrades_do_not_use_the_newest_tables() -> None:
    """The definitions change later, and an old upgrade must not change with them."""
    source = Path(upgrades_module.__file__).read_text(encoding="utf-8")
    used = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            used |= {*(getattr(node, "module", None) or "").split(".")}
            used |= {part for alias in node.names for part in alias.name.split(".")}
    assert "connection" in used
    assert "tables" not in used


def test_same_tables_have_no_differences() -> None:
    """The order of the columns does not matter, because a new one always comes last."""
    assert find_schema_differences(TABLES, STEPS) == []


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("ALTER TABLE person ADD COLUMN city TEXT", ["person: column city TEXT optional"]),
        ("CREATE INDEX ix_note_body ON note (body)", ["note: index ix_note_body (body)"]),
        ("CREATE UNIQUE INDEX one ON note (body)", ["note: unique index one (body)"]),
    ],
    ids=["column", "index", "unique-index"],
)
def test_upgrade_without_a_definition_is_reported(statement: str, expected: list[str]) -> None:
    """`tables.py` was forgotten."""
    steps = (*STEPS, Upgrade(4, "change", sql_steps(statement)))
    found = find_schema_differences(TABLES, steps)
    assert found == [f"only in the upgrades: {line}" for line in expected]


def test_definition_without_an_upgrade_is_reported() -> None:
    """An existing database would miss the table or the index."""
    lines = find_schema_differences(TABLES, (Upgrade(1, "people", sql_steps(PERSON_SQL)),))
    assert "only in the tables: note: index ix_note_person_id (person_id)" in lines
    assert "only in the tables: note: column body TEXT optional" in lines
    assert "only in the tables: person: column visits INTEGER optional" in lines
    assert "only in the upgrades: person: column visits TEXT optional" in lines


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        ("body TEXT", "body INTEGER", "column body TEXT optional"),
        ("body TEXT", "body TEXT NOT NULL", "column body TEXT optional"),
        ("CONSTRAINT pk_note ", "", "key pk_note (id)"),
        ("uq_note_body", "uq_note_text", "unique uq_note_body (body)"),
        ("UNIQUE (body)", "UNIQUE (body, id)", "unique uq_note_body (body)"),
        ("row_version >= 1", "row_version >= 0", "rule ck_note_row_version row_version >= 1"),
        ("ON DELETE CASCADE", "", "link fk_note_person_id (person_id) to person (id) CASCADE"),
        (
            "REFERENCES person",
            "REFERENCES note",
            "link fk_note_person_id (person_id) to person (id)",
        ),
        (" STRICT", "", "strict"),
    ],
    ids=["type", "required", "key", "name", "unique", "rule", "link", "target", "strict"],
)
def test_different_definition_is_reported(old: str, new: str, line: str) -> None:
    """A small difference counts too, because both must accept the same records."""
    assert old in NOTE_SQL
    change = sql_steps("DROP TABLE note", NOTE_SQL.replace(old, new))
    index = sql_steps("CREATE INDEX ix_note_person_id ON note (person_id)")
    steps = (*STEPS, Upgrade(4, "change", change), Upgrade(5, "index", index))
    found = find_schema_differences(TABLES, steps)
    assert any(problem.startswith(f"only in the tables: note: {line}") for problem in found)
    assert len(found) <= 2
