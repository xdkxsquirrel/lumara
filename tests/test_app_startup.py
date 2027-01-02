"""Starts Lumara in every kind of run and checks where it writes."""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path

import pytest

import lumara
from fakes import FixedClock
from lumara import app
from lumara.adapters.database import connection as connection_module
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.database.upgrades import UPGRADES, Upgrade, upgrade_database
from lumara.adapters.runtime.log_files import stop_logging
from lumara.adapters.runtime.paths import DATA_DIR_VARIABLE, DataMode, RunContext, resolve_paths
from lumara.engine.settings import LogLevel
from real_starts import (
    HIDDEN_START,
    ICON,
    LAUNCH_TIMEOUT_SECONDS,
    close_window,
    environment_for,
    run_script,
)
from storage_samples import RECORD_TABLES, TABLES, Person

# Every normal start opens a window.
pytestmark = pytest.mark.usefixtures("hidden_desktop")

PRIVATE = "Jane Example"
NEWEST = len(UPGRADES)
# An upgrade that comes after all real ones.
SAMPLES = Upgrade(NEWEST + 1, "add samples", TABLES.create_all)


@pytest.fixture(autouse=True)
def stop_after_test() -> Iterator[None]:
    """Close the log, because Windows cannot delete the temporary folder while it is open."""
    yield
    stop_logging()


def pretend_installation(root: Path, mode: DataMode) -> tuple[RunContext, Path]:
    """Create the files of an installation, and return its start and expected data folder."""
    repository, program = root / "repository", root / "program"
    for assets in (root / "bundle" / "assets", repository / "packaging" / "assets"):
        assets.mkdir(parents=True)
        shutil.copy(ICON, assets)
    (repository / "pyproject.toml").touch()
    program.mkdir()
    (program / "Lumara.exe").touch()
    data_dirs = {
        DataMode.OVERRIDE: root / "chosen",
        DataMode.PORTABLE: program / "data",
        DataMode.INSTALLED: root / "profile" / "Lumara",
        DataMode.SOURCE: repository / "data",
    }
    data_dir = data_dirs[mode]
    environment = {"LOCALAPPDATA": str(root / "profile")}
    if mode is DataMode.PORTABLE:
        data_dir.mkdir()
    if mode is DataMode.OVERRIDE:
        environment[DATA_DIR_VARIABLE] = str(data_dir)
    frozen = mode is not DataMode.SOURCE
    bundle = root / "bundle" if frozen else None
    return RunContext(frozen, program / "Lumara.exe", bundle, repository, environment), data_dir


def start(context: RunContext) -> int:
    """Start Lumara, close its window at once, and return the exit code."""
    return app.main([], context, close_window)


def files_in(folder: Path) -> set[Path]:
    """Return every file in the folder and its subfolders."""
    return {path for path in folder.rglob("*") if path.is_file()}


def program_files(root: Path) -> dict[Path, tuple[int, bytes]]:
    """Return the change time and content of everything that belongs to the program.

    A folder's change time also shows a file that was created in it and deleted again.
    """
    folders = (root / "bundle", root / "repository" / "packaging")
    paths = [path for folder in folders for path in (folder, *folder.rglob("*"))]
    return {
        path: (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else b"")
        for path in paths
    }


def read_log(data_dir: Path) -> str:
    """Return the log in a data folder."""
    return (data_dir / "logs" / "lumara.log").read_text(encoding="utf-8")


def log_messages(data_dir: Path) -> list[str]:
    """Return each line of the log from the level on, without its time."""
    lines = read_log(data_dir).splitlines()
    return [re.sub(r"^\S+Z ", "", line) for line in lines]


def use_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give Lumara the tables of a later version, in addition to its own."""
    monkeypatch.setattr(app, "UPGRADES", (*UPGRADES, SAMPLES))
    monkeypatch.setattr(app, "RECORD_TABLES", {**app.RECORD_TABLES, **RECORD_TABLES})


# --- A normal start ------------------------------------------------------------------------


@pytest.mark.parametrize("mode", DataMode)
def test_first_start_creates_the_log_and_the_database(
    mode: DataMode, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each kind of run uses its own data folder, and leaves the program's files alone."""
    context, data_dir = pretend_installation(tmp_path, mode)
    files, program = files_in(tmp_path), program_files(tmp_path)
    assert start(context) == app.EXIT_OK
    assert program_files(tmp_path) == program
    # SQLite deletes its two helper files when the database is closed.
    created = {data_dir / "logs" / "lumara.log", data_dir / "lumara.db"}
    assert files_in(tmp_path) - files == created
    assert log_messages(data_dir) == [
        f"INFO lumara.app Started Lumara {lumara.__version__} with {mode}",
        "INFO lumara.app Created a new database",
        f"INFO lumara.app Opened the database with upgrade {NEWEST}",
    ]
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "")
    assert logging.getLogger("lumara").handlers == []


@pytest.mark.parametrize("mode", DataMode)
def test_settings_come_from_the_data_folder(mode: DataMode, tmp_path: Path) -> None:
    """The stored log level is used from the first line on."""
    context, data_dir = pretend_installation(tmp_path, mode)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "settings.json").write_text('{"log_level": "warning"}', encoding="utf-8")
    runtime = app.start_runtime(context)
    assert runtime.paths == resolve_paths(context)
    assert runtime.paths.settings_path == data_dir / "settings.json"
    assert runtime.loaded.settings.log_level is LogLevel.WARNING
    logging.getLogger("lumara.test").warning("Still open")
    assert read_log(data_dir).count("\n") == 1


@pytest.mark.parametrize(
    ("content", "field"),
    [(f"{{{PRIVATE}", "settings.json"), (f'{{"log_level": "{PRIVATE}"}}', "log_level")],
    ids=["damaged", "not-allowed"],
)
def test_settings_problem_does_not_stop_the_start(
    content: str, field: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user gets one line per problem, and the log only says how many there were."""
    context, data_dir = pretend_installation(tmp_path, DataMode.INSTALLED)
    data_dir.mkdir(parents=True)
    (data_dir / "settings.json").write_text(content, encoding="utf-8")
    assert start(context) == app.EXIT_OK
    captured = capsys.readouterr()
    assert re.fullmatch(rf"{re.escape(field)}: The .+\n", captured.err)
    assert captured.out == ""
    assert "WARNING lumara.app Stored settings that were not used: 1" in log_messages(data_dir)
    assert PRIVATE not in captured.err + read_log(data_dir)


@pytest.mark.parametrize("mode", DataMode)
def test_later_start_keeps_every_record(
    mode: DataMode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same record is there after a normal finish, and nothing is created again."""
    use_samples(monkeypatch)
    context, data_dir = pretend_installation(tmp_path, mode)
    first = app.start_runtime(context)
    assert first.paths.database_path == data_dir / "lumara.db"
    with first.storage.write() as work:
        person = work.add(Person(PRIVATE, visits=3))
    app.stop_runtime(first)
    second = app.start_runtime(context)
    with second.storage.read() as view:
        assert view.get(Person, person.id) == person
    app.stop_runtime(second)
    assert "INFO lumara.app Created a new database" in log_messages(data_dir)[:3]
    assert log_messages(data_dir)[3:] == [
        f"INFO lumara.app Started Lumara {lumara.__version__} with {mode}",
        f"INFO lumara.app Opened the database with upgrade {NEWEST + 1}",
    ]


@pytest.mark.parametrize("before", range(NEWEST + 1))
def test_start_upgrades_an_older_database(
    before: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database from every earlier version works, and the log says where it came from."""
    context, data_dir = pretend_installation(tmp_path, DataMode.INSTALLED)
    with monkeypatch.context() as earlier:
        earlier.setattr(app, "UPGRADES", UPGRADES[:before])
        assert start(context) == app.EXIT_OK
    use_samples(monkeypatch)
    assert start(context) == app.EXIT_OK
    assert log_messages(data_dir)[4:] == [
        f"INFO lumara.app Upgraded the database from {before} to {NEWEST + 1}",
        f"INFO lumara.app Opened the database with upgrade {NEWEST + 1}",
    ]


def test_log_is_closed_after_the_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A problem while closing the database can still be recorded."""
    context, data_dir = pretend_installation(tmp_path, DataMode.INSTALLED)
    message = logging.getLogger("lumara.test").info
    monkeypatch.setattr(SqlStorage, "close", lambda storage: message("Closing"))
    app.stop_runtime(app.start_runtime(context))
    assert log_messages(data_dir)[-1] == "INFO lumara.test Closing"
    assert logging.getLogger("lumara").handlers == []


# --- A start that cannot work --------------------------------------------------------------


def choose_program_folder(context: RunContext, data_dir: Path) -> RunContext:
    """Ask for a data folder among the program's own files."""
    environment = {DATA_DIR_VARIABLE: str(context.bundle_dir)}
    return RunContext(True, context.executable, context.bundle_dir, data_dir, environment)


def block_data_folder(context: RunContext, data_dir: Path) -> RunContext:
    """Put a file where the data folder should be."""
    data_dir.parent.mkdir()
    data_dir.touch()
    return context


def block_settings(context: RunContext, data_dir: Path) -> RunContext:
    """Put a folder where the settings file should be, which Windows refuses to read."""
    (data_dir / "settings.json").mkdir(parents=True)
    return context


def block_log(context: RunContext, data_dir: Path) -> RunContext:
    """Put a folder where the log file should be."""
    (data_dir / "logs" / "lumara.log").mkdir(parents=True)
    return context


@pytest.mark.parametrize(
    ("block", "expected"),
    [
        (choose_program_folder, "It belongs to the program"),
        (block_data_folder, "Lumara cannot use the data folder"),
        (block_settings, "Lumara cannot read the settings file"),
        (block_log, "Close other programs that use the file"),
    ],
)
def test_unusable_folder_gives_a_plain_message(
    block: Callable[[RunContext, Path], RunContext],
    expected: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    message_boxes: list[tuple[str, str]],
) -> None:
    """Lumara explains the problem in one line and in a message box, and changes nothing."""
    context = block(*pretend_installation(tmp_path, DataMode.INSTALLED))
    files = files_in(tmp_path)
    # Scripts depend on the number itself, so the constant alone is not enough here.
    assert start(context) == app.EXIT_FAILURE == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert expected in captured.err
    assert captured.err.count("\n") == 1
    assert ".." not in captured.err
    assert message_boxes == [("Lumara could not start", captured.err.rstrip("\n"))]
    assert files_in(tmp_path) == files
    assert logging.getLogger("lumara").handlers == []


def damage(path: Path) -> None:
    """Write a file that is not a database."""
    path.write_bytes(b"This is not a database. " * 1000)


def use_newer_version(path: Path) -> None:
    """Create a database with an upgrade that this version does not have."""
    upgrade_database(path, (*UPGRADES, SAMPLES), FixedClock())


def use_other_program(path: Path) -> None:
    """Create a database that Lumara has never used."""
    with closing(sqlite3.connect(path)) as other, other:
        other.execute("CREATE TABLE recipe (name TEXT)")


@pytest.mark.parametrize(
    ("prepare", "expected"),
    [
        (damage, "is damaged or does not belong to Lumara"),
        (use_newer_version, "Install the newest version"),
        (use_other_program, "does not belong to Lumara. Move it to another folder"),
        (Path.mkdir, "SQLite reported: unable to open database file"),
    ],
    ids=["damaged", "newer", "other-program", "folder"],
)
def test_unusable_database_gives_a_plain_message(
    prepare: Callable[[Path], None],
    expected: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    message_boxes: list[tuple[str, str]],
) -> None:
    """The user learns where the file is, and the log only that there was a problem."""
    (tmp_path / PRIVATE).mkdir()
    context, data_dir = pretend_installation(tmp_path / PRIVATE, DataMode.INSTALLED)
    data_dir.mkdir(parents=True)
    path = data_dir / "lumara.db"
    prepare(path)
    files = {file: file.read_bytes() for file in files_in(data_dir)}
    assert start(context) == app.EXIT_FAILURE
    captured = capsys.readouterr()
    assert captured.out == ""
    assert expected in captured.err
    assert str(path) in captured.err
    assert captured.err.count("\n") == 1
    assert message_boxes == [("Lumara could not start", captured.err.rstrip("\n"))]
    assert logging.getLogger("lumara").handlers == []
    log = data_dir / "logs" / "lumara.log"
    assert {file: file.read_bytes() for file in files_in(data_dir) - {log}} == files
    assert log_messages(data_dir)[1:3] == [
        "ERROR lumara.app The database cannot be used",
        "  StorageError",
    ]
    assert PRIVATE not in read_log(data_dir)


def test_busy_database_gives_a_plain_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another window that never finishes does not keep this one waiting forever."""
    monkeypatch.setattr(connection_module, "BUSY_WAIT_SECONDS", 0.2)
    context, data_dir = pretend_installation(tmp_path, DataMode.INSTALLED)
    data_dir.mkdir(parents=True)
    path = data_dir / "lumara.db"
    with closing(sqlite3.connect(path, isolation_level=None)) as other_window:
        other_window.execute("BEGIN EXCLUSIVE")
        assert start(context) == app.EXIT_FAILURE
    assert path.read_bytes() == b""
    expected = "Another Lumara window is saving. Wait a moment, and try again.\n"
    assert capsys.readouterr().err == expected
    assert "ERROR lumara.app The database cannot be used" in log_messages(data_dir)
    # The same window can be started again as soon as the other one is done.
    assert start(context) == app.EXIT_OK


@pytest.mark.parametrize("option", ["--version", "--help", "--no-such-option"])
def test_simple_options_open_no_folder(
    option: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They also work on a computer where the data folder is unusable."""
    monkeypatch.setattr(RunContext, "current", lambda: pytest.fail("Read the environment"))
    monkeypatch.setattr(tk, "Tk", lambda **_: pytest.fail("Opened a window"))
    context, _ = pretend_installation(tmp_path, DataMode.INSTALLED)
    before = sorted(tmp_path.rglob("*"))
    for given in (None, context):
        # `argparse` ends the program by itself, except after --version.
        try:
            app.main([option], given)
        except SystemExit as finished:
            assert finished.code == (2 if option == "--no-such-option" else 0)
    assert sorted(tmp_path.rglob("*")) == before


# --- Real processes ------------------------------------------------------------------------


# The launcher itself has no way to close the window, so it gets a `main` that does.
LAUNCHER = """
import functools, runpy
from real_starts import close_window
app.main = functools.partial(app.main, [], on_ready=close_window)
runpy.run_module("lumara", run_name="__main__")
"""


def test_real_start(tmp_path: Path) -> None:
    """`python -m lumara` uses the chosen folder, and its name does not reach the log."""
    data_dir = tmp_path / PRIVATE
    result = run_script(data_dir, LAUNCHER)
    assert (result.returncode, result.stdout, result.stderr) == (app.EXIT_OK, "", "")
    started = f"INFO lumara.app Started Lumara {lumara.__version__} with DataMode.OVERRIDE"
    assert log_messages(data_dir)[0] == started
    assert PRIVATE not in read_log(data_dir)
    assert files_in(data_dir) == {data_dir / "logs" / "lumara.log", data_dir / "lumara.db"}


START_TOGETHER = f"""{HIDDEN_START}
import time
from real_starts import close_window

# All processes wait for the same moment, because Python starts at a different speed in each.
time.sleep(max(0.0, float(sys.argv[1]) - time.time()))
sys.exit(app.main([], on_ready=close_window))
"""


def test_windows_that_start_together(tmp_path: Path) -> None:
    """All of them work in a new data folder, and only one creates the database."""
    data_dir, count = tmp_path / "new", 4
    command = [sys.executable, "-c", START_TOGETHER, str(time.time() + 2)]
    environment = environment_for(data_dir)
    pipes = {"stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE, "encoding": "utf-8"}
    windows = [subprocess.Popen(command, env=environment, **pipes) for _ in range(count)]
    try:
        problems = [window.communicate(timeout=LAUNCH_TIMEOUT_SECONDS)[1] for window in windows]
    finally:
        # Python does not end them by itself after a timeout. It does nothing if one has ended.
        for window in windows:
            window.kill()
    assert problems == [""] * count
    assert [window.returncode for window in windows] == [app.EXIT_OK] * count
    messages = log_messages(data_dir)
    opened = f"INFO lumara.app Opened the database with upgrade {NEWEST}"
    assert messages.count(opened) == count
    assert messages.count("INFO lumara.app Created a new database") == 1
    assert files_in(data_dir) == {data_dir / "logs" / "lumara.log", data_dir / "lumara.db"}


CRASH = f"""
def crash(window):
    raise ValueError({PRIVATE!r})

app.main([], on_ready=crash)
"""


def test_crash_after_the_start_is_recorded(tmp_path: Path) -> None:
    """The log is still open when Python reports an unexpected error."""
    result = run_script(tmp_path, CRASH)
    assert result.returncode == 1
    assert f"ValueError: {PRIVATE}" in result.stderr
    log = read_log(tmp_path)
    assert re.search(r"^\S+Z CRITICAL \S+ Unexpected ValueError$", log, re.MULTILINE)
    assert re.search(r"^ +app\.py:\d+ in main$", log, re.MULTILINE)
    assert PRIVATE not in log
    # The next start works, although the database was not closed.
    assert run_script(tmp_path, LAUNCHER).returncode == app.EXIT_OK


def test_tests_cannot_open_real_data(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Without any preparation, a test gets an empty temporary data folder."""
    paths = resolve_paths(RunContext.current())
    assert paths.mode is DataMode.OVERRIDE
    assert paths.data_dir.is_relative_to(tmp_path_factory.getbasetemp())
    assert list(paths.data_dir.iterdir()) == []
