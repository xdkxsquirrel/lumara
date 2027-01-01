"""Checks that the log keeps every line within its limits, whatever other programs do with it."""

from __future__ import annotations

import io
import logging
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

import pytest

from lumara.adapters.runtime import log_files
from lumara.adapters.runtime.log_files import LogFileHandler, start_logging, stop_logging
from lumara.adapters.runtime.log_format import SafeFormatter
from lumara.engine.settings import LogLevel

LOG = logging.getLogger("lumara.test")
NAME = "Jane Example"

# Room for seven lines, so that a few dozen lines fill every file.
SMALL_FILE = 400
OLDER_NAMES = [f"lumara.log.{number}" for number in (5, 4, 3, 2, 1)]
# Every name that Lumara may use, from the oldest lines to the newest.
ALL_NAMES = [*OLDER_NAMES, "lumara.log.next", "lumara.log"]

GENERIC_READ = 0x80000000


@pytest.fixture(autouse=True)
def stop_after_test() -> Iterator[None]:
    """Close the log, because Windows cannot delete the temporary folder while it is open."""
    yield
    stop_logging()


@pytest.fixture
def small_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the files small enough to fill them in a test."""
    monkeypatch.setattr(log_files, "MAX_FILE_BYTES", SMALL_FILE)


def write_lines(numbers: range) -> None:
    """Write one numbered line for each number."""
    for number in numbers:
        LOG.info("Line %d", number)


def read_log(folder: Path) -> str:
    """Return the current log file."""
    return (folder / "lumara.log").read_text(encoding="utf-8")


def file_names(folder: Path) -> list[str]:
    """Return the names of all files in the folder, from the oldest lines to the newest."""
    return sorted((path.name for path in folder.iterdir()), key=ALL_NAMES.index)


def read_numbers(folder: Path) -> list[int]:
    """Return the numbers of all lines in all files, in the order in which they were written."""
    text = "".join((folder / name).read_text(encoding="utf-8") for name in file_names(folder))
    line = re.compile(r"\S+Z INFO lumara\.test Line (\d+)")
    matches = [line.fullmatch(content) for content in text.splitlines()]
    assert all(matches), "A line is damaged"
    return [int(match[1]) for match in matches if match]


def assert_no_gap(numbers: list[int], end: int) -> None:
    """Fail when a line is missing, repeated, or out of order. Only the oldest may be gone."""
    assert numbers
    assert numbers == list(range(numbers[0], end))


@contextmanager
def opened_without_sharing(path: Path) -> Iterator[Callable[[], None]]:
    """Open a file so that no other program can, and give a function that closes it early."""
    handle = log_files._KERNEL32.CreateFileW(
        str(path), GENERIC_READ, 0, None, log_files.OPEN_ALWAYS, 0, None
    )
    assert handle != log_files.INVALID_HANDLE
    close = log_files._KERNEL32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    file = [handle]

    def release() -> None:
        """Close the file once."""
        if file:
            close(file.pop())

    try:
        yield release
    finally:
        release()


# --- What is recorded ----------------------------------------------------------------------


def test_line_is_safe_and_in_utf8(tmp_path: Path) -> None:
    """The file can be read while Lumara runs, and holds no values that could be private."""
    start_logging(tmp_path, LogLevel.INFO)
    LOG.info("Größe geprüft für %s", NAME)
    line = (tmp_path / "lumara.log").read_bytes().decode("utf-8")
    assert re.fullmatch(r"\S+Z INFO lumara\.test Größe geprüft für <hidden str>\r\n", line)


@pytest.mark.parametrize("level", LogLevel)
def test_level(level: LogLevel, tmp_path: Path) -> None:
    """Every level in the settings keeps its own kind of message and the more serious ones."""
    names = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    start_logging(tmp_path, level)
    for name in names:
        LOG.log(logging.getLevelNamesMapping()[name], "Message")
    kept = [line.split()[1] for line in read_log(tmp_path).splitlines()]
    assert kept == names[names.index(level.name) :]


def test_other_libraries_are_kept_apart(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Their messages stay out of the file, and their handlers do not get Lumara's messages."""
    start_logging(tmp_path, LogLevel.DEBUG)
    logging.getLogger("otherlibrary").error("From another library")
    logging.getLogger().error("From no library")
    LOG.error("From Lumara")
    assert read_log(tmp_path).count("\n") == 1
    assert "From Lumara" in read_log(tmp_path)
    assert "From Lumara" not in caplog.messages


# --- Files of limited size -----------------------------------------------------------------


def test_limits() -> None:
    """The product keeps five older files of at most 1 MB, as the specification says."""
    assert (log_files.MAX_FILE_BYTES, log_files.OLDER_FILES) == (1_000_000, 5)


@pytest.mark.usefixtures("small_files")
def test_rotation_keeps_the_newest_lines(tmp_path: Path) -> None:
    """A full file becomes the newest older file, and the oldest one is deleted."""
    start_logging(tmp_path, LogLevel.INFO)
    write_lines(range(100))
    assert file_names(tmp_path) == [*OLDER_NAMES, "lumara.log"]
    assert_no_gap(read_numbers(tmp_path), 100)
    line_size = len("2026-12-31T23:59:59.123Z INFO lumara.test Line 99\r\n")
    for name in OLDER_NAMES:
        # A file is not replaced before the next line would pass the limit.
        assert SMALL_FILE - line_size <= (tmp_path / name).stat().st_size <= SMALL_FILE


@pytest.mark.usefixtures("small_files")
def test_restart_continues_the_same_files(tmp_path: Path) -> None:
    """Lines from the last run stay, and count towards the limit."""
    for first in range(0, 20, 5):
        start_logging(tmp_path, LogLevel.INFO)
        write_lines(range(first, first + 5))
        stop_logging()
    assert read_numbers(tmp_path) == list(range(20))
    assert file_names(tmp_path) == ["lumara.log.2", "lumara.log.1", "lumara.log"]


# --- Other programs ------------------------------------------------------------------------


@pytest.mark.usefixtures("small_files")
@pytest.mark.parametrize("name", ["lumara.log", "lumara.log.1", "lumara.log.3", "lumara.log.5"])
def test_open_in_another_program(name: str, tmp_path: Path) -> None:
    """No line is lost while a program has one of the files open, and rotation works again later."""
    start_logging(tmp_path, LogLevel.INFO)
    write_lines(range(100))
    before = read_numbers(tmp_path)
    with (tmp_path / name).open(encoding="utf-8"):
        write_lines(range(100, 160))
        during = read_numbers(tmp_path)
        assert_no_gap(during, 160)
        # These files cannot be replaced, so there is no reason to delete an older line.
        if name in {"lumara.log", "lumara.log.5"}:
            assert during[0] == before[0]
        assert (tmp_path / "lumara.log").stat().st_size > SMALL_FILE
    # Enough lines to replace every file that grew too large.
    write_lines(range(160, 260))
    assert_no_gap(read_numbers(tmp_path), 260)
    assert file_names(tmp_path) == [*OLDER_NAMES, "lumara.log"]
    assert all(path.stat().st_size <= SMALL_FILE for path in tmp_path.iterdir())


@pytest.mark.usefixtures("small_files")
def test_full_file_waits_for_the_other_window(tmp_path: Path) -> None:
    """A window never renames the file that another window still writes to."""
    other_window = LogFileHandler(tmp_path / "lumara.log")
    start_logging(tmp_path, LogLevel.INFO)
    write_lines(range(50))
    assert file_names(tmp_path) == ["lumara.log"]
    other_window.close()
    write_lines(range(50, 55))
    assert file_names(tmp_path) == ["lumara.log.1", "lumara.log"]
    assert read_numbers(tmp_path) == list(range(55))


def test_two_windows_write_at_the_same_time(tmp_path: Path) -> None:
    """Lines from two Lumara windows never overwrite each other."""
    # With Python's normal way to open a file, far fewer lines than this are enough to lose some.
    count = 3000
    handlers = [LogFileHandler(tmp_path / "lumara.log") for _ in range(2)]
    record = logging.LogRecord("lumara.test", logging.INFO, "app.py", 1, "Line", (), None)
    together = threading.Barrier(len(handlers))

    def write(handler: LogFileHandler) -> None:
        """Write all lines of one window."""
        together.wait()
        for _ in range(count):
            handler.handle(record)

    threads = [threading.Thread(target=write, args=(handler,)) for handler in handlers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for handler in handlers:
        handler.close()
    assert read_log(tmp_path).splitlines() == ["Line"] * count * len(handlers)


def test_short_lock_is_waited_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows refuses the file for a moment while another Lumara window renames it."""
    # Much longer than the lock, so that a busy computer cannot fail this test.
    monkeypatch.setattr(log_files, "MAX_OPEN_WAIT_SECONDS", 30)
    with opened_without_sharing(tmp_path / "lumara.log") as release:
        timer = threading.Timer(0.05, release)
        timer.start()
        start_logging(tmp_path, LogLevel.INFO)
        timer.join()
    write_lines(range(1))
    assert read_numbers(tmp_path) == [0]


def test_long_lock_is_reported(tmp_path: Path) -> None:
    """Lumara does not wait forever for a program that keeps the file to itself."""
    with (
        opened_without_sharing(tmp_path / "lumara.log"),
        pytest.raises(PermissionError) as caught,
    ):
        start_logging(tmp_path, LogLevel.INFO)
    assert caught.value.winerror == log_files.ERROR_SHARING_VIOLATION


def test_other_refusals_are_not_waited_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Waiting cannot make a write-protected file writable."""
    monkeypatch.setattr(time, "sleep", lambda seconds: pytest.fail("Waited"))
    path = tmp_path / "lumara.log"
    path.touch()
    path.chmod(0o444)
    with pytest.raises(PermissionError):
        start_logging(tmp_path, LogLevel.INFO)
    path.chmod(0o666)


# --- Lines that cannot be written ----------------------------------------------------------


def fail_to_format(formatter: SafeFormatter, record: logging.LogRecord) -> str:
    """Fail with an error that holds private text."""
    raise OSError(NAME)


def test_lost_line_is_reported_without_its_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Python would print the message's values and the text of the error."""
    start_logging(tmp_path, LogLevel.INFO)
    monkeypatch.setattr(SafeFormatter, "format", fail_to_format)
    LOG.info("Saved %s", NAME)
    assert capsys.readouterr() == ("", "Lumara could not write a line to its log: OSError\n")


class BrokenOutput(io.StringIO):
    """Error output that is gone, such as a closed console."""

    def write(self, text: str) -> int:
        """Fail like a broken pipe."""
        raise BrokenPipeError


@pytest.mark.parametrize("output", [None, BrokenOutput()], ids=["none", "broken"])
def test_lost_line_without_error_output(
    output: io.StringIO | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A problem with the log never stops the work that wrote the line."""
    start_logging(tmp_path, LogLevel.INFO)
    monkeypatch.setattr(SafeFormatter, "format", fail_to_format)
    monkeypatch.setattr(sys, "stderr", output)
    LOG.info("Saved %s", NAME)
    assert capsys.readouterr().out == ""


@pytest.mark.usefixtures("small_files")
def test_logging_continues_after_a_lost_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file that cannot be opened once is opened again for the next line."""
    start_logging(tmp_path, LogLevel.INFO)
    open_file, refusals = log_files._open_for_append, [OSError("Disk full")]

    def refuse_once(path: str, flags: int) -> int:
        """Fail the first time, and then open the file."""
        if refusals:
            raise refusals.pop()
        return open_file(path, flags)

    monkeypatch.setattr(log_files, "_open_for_append", refuse_once)
    write_lines(range(20))
    numbers = read_numbers(tmp_path)
    assert len(numbers) == 19
    assert (numbers[0], numbers[-1]) == (0, 19)
    assert capsys.readouterr().err.count("\n") == 1


# --- Start and stop ------------------------------------------------------------------------


def current_state() -> tuple[object, ...]:
    """Return everything outside the log folder that logging changes."""
    logger = logging.getLogger("lumara")
    hooks = (sys.excepthook, threading.excepthook)
    return (logger.level, logger.propagate, list(logger.handlers), *hooks)


def test_stop_restores_everything(tmp_path: Path) -> None:
    """After the last stop, the folder can be deleted. A stop without a start does nothing."""
    before = current_state()
    stop_logging()
    start_logging(tmp_path, LogLevel.DEBUG)
    started = current_state()
    assert all(new != old for new, old in zip(started, before, strict=True))
    stop_logging()
    assert current_state() == before
    stop_logging()
    shutil.rmtree(tmp_path)


@pytest.mark.parametrize("second", ["", "second"], ids=["same-folder", "other-folder"])
def test_second_start_replaces_the_first(second: str, tmp_path: Path) -> None:
    """Each line is written once, only to the new place, and one stop is enough."""
    before = current_state()
    first_folder, second_folder = tmp_path / "first", tmp_path / (second or "first")
    for folder in (first_folder, second_folder):
        folder.mkdir(exist_ok=True)
        start_logging(folder, LogLevel.INFO)
    write_lines(range(3))
    assert read_numbers(second_folder) == [0, 1, 2]
    if second:
        assert read_log(first_folder) == ""
        shutil.rmtree(first_folder)
    stop_logging()
    assert current_state() == before


def test_failed_start_changes_nothing(tmp_path: Path) -> None:
    """The log that is already open continues."""
    start_logging(tmp_path, LogLevel.INFO)
    before = current_state()
    with pytest.raises(FileNotFoundError):
        start_logging(tmp_path / "missing", LogLevel.DEBUG)
    assert current_state() == before
    write_lines(range(1))
    assert read_numbers(tmp_path) == [0]


# --- Unexpected errors ---------------------------------------------------------------------

PROGRAM = """
import sys, threading
from pathlib import Path
from lumara.adapters.runtime.log_files import start_logging
from lumara.engine.settings import LogLevel

def fail():
    raise {error}({text!r})

start_logging(Path(sys.argv[1]), LogLevel.ERROR)
{start}
"""
STARTS = {"main": "fail()", "thread": "threading.Thread(target=fail).start()"}


def run_program(folder: Path, error: str, start: str) -> str:
    """Run a real program that ends with an error, and return its error output."""
    code = PROGRAM.format(error=error, text=NAME, start=STARTS[start])
    command = [sys.executable, "-c", code, str(folder)]
    # Ten times longer than a slow computer needs, so that a stuck program fails the test.
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    return result.stderr


@pytest.mark.parametrize("start", STARTS)
def test_unexpected_error_is_recorded(start: str, tmp_path: Path) -> None:
    """The log shows the type and place of the error, and Python still prints it as before."""
    output = run_program(tmp_path, "ValueError", start)
    assert f"ValueError: {NAME}" in output
    first, kind, *steps = read_log(tmp_path).splitlines()
    assert re.fullmatch(r"\S+Z CRITICAL lumara\.adapters\.\S+ Unexpected ValueError", first)
    assert kind == "  ValueError"
    assert steps[-1] == "    <string>:8 in fail"
    assert not any(name in read_log(tmp_path) for name in NAME.split())


@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("error", ["KeyboardInterrupt", "SystemExit"])
def test_end_on_purpose_is_not_recorded(error: str, start: str, tmp_path: Path) -> None:
    """Ctrl+C and a normal exit are not errors. Python still handles them as before."""
    output = run_program(tmp_path, error, start)
    # Python prints nothing for an exit in another thread.
    assert (NAME in output) == ((error, start) != ("SystemExit", "thread"))
    assert read_log(tmp_path) == ""


def test_thread_error_without_details(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Python can report a thread's error with nothing but its type."""
    passed_on: list[object] = []
    monkeypatch.setattr(threading, "excepthook", passed_on.append)
    start_logging(tmp_path, LogLevel.ERROR)
    details = threading.ExceptHookArgs((ValueError, None, None, None))
    threading.excepthook(details)
    assert read_log(tmp_path).endswith(" Unexpected ValueError\n")
    assert passed_on == [details]
