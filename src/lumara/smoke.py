"""Checks that this copy of Lumara works: `--headless-smoke`.

The checks start the real program with an empty temporary data folder. Nobody sees the window, and
nobody has to click. The finished program has no console, so the result can also go to a file.
"""

from __future__ import annotations

import faulthandler
import gc
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from lumara import __version__
from lumara.engine.settings import Theme
from lumara.ui.main_window import MainWindow
from lumara.ui.worker import JobControl, JobHandlers

# A normal run takes one or two seconds. This leaves room for the first start of the .exe on a
# slow computer, where a virus scanner reads every file.
LIMIT_SECONDS = 60.0
# A virus scanner can hold a new file open for a moment, and this is no mistake in Lumara.
DELETE_SECONDS = 5.0
_DELETE_RETRY_SECONDS = 0.1
# The usual number of the error output, which `faulthandler` needs instead of the Python object.
_ERROR_OUTPUT = 2

UseWindow = Callable[[MainWindow], None]
OnError = Callable[[BaseException], None]


class SmokeError(Exception):
    """A check has found something wrong that caused no error by itself."""


@dataclass(frozen=True)
class SmokeTarget:
    """What the checks work with.

    Attributes:
        start: Runs Lumara with a theme until its window is closed. Calls the first function once
            the window is open, and the second one for each error in a click or a timer. Raises
            all other errors. Nothing is shown to the user.
        assets_dir: The files that ship with Lumara.
        log_path: The log that a start writes.
        database_path: The database that a start creates.
    """

    start: Callable[[Theme, UseWindow, OnError], None]
    assets_dir: Path
    log_path: Path
    database_path: Path


class _Report:
    """Writes each line to the console, if there is one, and to a file, if it was asked for."""

    def __init__(self, path: Path | None, cleanup: ExitStack) -> None:
        """Open the file.

        Raises:
            OSError: If the file cannot be written.
        """
        # Python has no output objects in a program without a console, and the number of the error
        # output can belong to any other file there.
        if path is None and sys.stderr is None:
            path = Path(os.devnull)
        self._file = cleanup.enter_context(path.open("w", encoding="utf-8")) if path else None

    def write(self, line: str) -> None:
        """Write one line at once, so that nothing is lost if the program ends suddenly."""
        # A console cannot show every letter, and an error text can have the name of a folder.
        print(line.encode("ascii", "backslashreplace").decode(), flush=True)
        if self._file is not None:
            print(line, file=self._file, flush=True)

    def limit_time(self) -> None:
        """End the program with code 1 after a while, and write where it hangs.

        Python does this without the thread that hangs, so it always works.
        """
        output = _ERROR_OUTPUT if self._file is None else self._file
        faulthandler.dump_traceback_later(LIMIT_SECONDS, exit=True, file=output)


def run_smoke(prepare: Callable[[Path], SmokeTarget], report_path: Path | None) -> bool:
    """Run every check until one fails.

    Args:
        prepare: Returns what to check. Receives the empty data folder that Lumara must use.
        report_path: The file for the result, or None for the console alone.

    Returns:
        True if this copy of Lumara works.

    Raises:
        OSError: If the report cannot be written.
    """
    with ExitStack() as cleanup:
        report = _Report(report_path, cleanup)
        report.limit_time()
        cleanup.callback(faulthandler.cancel_dump_traceback_later)
        data_dir = Path(tempfile.mkdtemp(prefix="lumara-smoke-"))
        # Only a failed check leaves something to delete here.
        cleanup.callback(shutil.rmtree, data_dir, ignore_errors=True)
        passed = _run_checks(prepare, data_dir, report)
        report.write(f"Lumara {__version__}: smoke test {'passed' if passed else 'failed'}")
    return passed


def _run_checks(prepare: Callable[[Path], SmokeTarget], data_dir: Path, report: _Report) -> bool:
    """Write one line for each check, and the details of the first one that fails."""
    name = "data folder"
    try:
        target = prepare(data_dir)
        checks: list[tuple[str, Callable[[], None]]] = [
            ("program files", partial(_check_assets, target.assets_dir)),
            *((f"{theme.value} theme", partial(_check_start, target, theme)) for theme in Theme),
            ("clean end", partial(_delete_folder, data_dir)),
        ]
        for name, check in checks:
            check()
            report.write(f"ok: {name}")
    except Exception as error:
        report.write(f"FAILED: {name}: {type(error).__name__}: {error}")
        # The data folder was empty, so this cannot show anything about a customer.
        report.write(traceback.format_exc())
        return False
    return True


def _check_assets(folder: Path) -> None:
    """Read every file that ships with Lumara.

    Raises:
        SmokeError: If there are none.
        OSError: If one cannot be read.
    """
    files = [path for path in folder.rglob("*") if path.is_file()]
    if not files:
        raise SmokeError(f"There are no files in {folder}")
    for file in files:
        file.read_bytes()


class _Visit:
    """Does in one window what a user does. The job at the end closes the window.

    Attributes:
        errors: What went wrong in a click, a timer, or the job.
        threads: The number of the thread that ran the job.
    """

    def __init__(self) -> None:
        self.errors: list[BaseException] = []
        self.threads: list[int] = []
        # Known once all areas are open. Before that, closing it would only cause more errors.
        self._window: MainWindow | None = None

    def use(self, window: MainWindow) -> None:
        """Open every area, and start a job."""
        for key in window.area_keys:
            window.show_area(key)
            window.tabs.update()
        self._window = window
        window.worker.submit_job("Smoke test", _find_thread, JobHandlers(self._finish, self.fail))

    def fail(self, error: BaseException) -> None:
        """Remember an error, and do not go on."""
        self.errors.append(error)
        self._end()

    def _finish(self, thread: int) -> None:
        """Remember the result of the job."""
        self.threads.append(thread)
        self._end()

    def _end(self) -> None:
        """Close the window, which also ends the main loop, and forget it."""
        window, self._window = self._window, None
        if window is not None:
            window.close()


def _check_start(target: SmokeTarget, theme: Theme) -> None:
    """Start Lumara, open every area, run a job, and close the window.

    Raises:
        Exception: Whatever went wrong on the way.
    """
    visit = _Visit()
    target.start(theme, visit.use, visit.fail)
    # The parts of a closed window refer to each other, so Python deletes them at some later time,
    # and in whichever thread is running then. With Tk 8.6, a background thread of the next window
    # would end the whole program by doing this.
    gc.collect()
    if visit.errors:
        raise visit.errors[0]
    if visit.threads in ([], [threading.get_ident()]):
        raise SmokeError("The job did not run in the background")
    _check_files(target)


def _find_thread(_control: JobControl) -> int:
    """Return the number of the thread that runs the job."""
    return threading.get_ident()


def _check_files(target: SmokeTarget) -> None:
    """Check what the start has written.

    Raises:
        SmokeError: If the database is empty, or the log has a problem.
        OSError: If one of the files is missing.
    """
    if target.database_path.stat().st_size == 0:
        raise SmokeError("The database is empty")
    for line in target.log_path.read_text(encoding="utf-8").splitlines():
        # A new and complete copy has nothing to warn about. A missing icon is only a warning.
        if any(f" {level} " in line for level in ("WARNING", "ERROR", "CRITICAL")):
            raise SmokeError(f"The log has a problem: {line}")


def _delete_folder(folder: Path) -> None:
    """Delete the data folder, which Windows refuses while Lumara still uses a file in it.

    Raises:
        OSError: If a file is still open after a few seconds.
    """
    give_up = time.monotonic() + DELETE_SECONDS
    while folder.exists():
        try:
            shutil.rmtree(folder)
        except OSError:
            if time.monotonic() > give_up:
                raise
            time.sleep(_DELETE_RETRY_SECONDS)
