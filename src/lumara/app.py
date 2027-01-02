"""Composition root: reads the command line, connects the layers, and opens the main window.

This is the only module allowed to import `lumara.adapters`.
"""

from __future__ import annotations

import argparse
import logging
import sys
import tkinter as tk
from collections.abc import Callable, Sequence
from contextlib import ExitStack, suppress
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from lumara import __version__
from lumara.adapters.database.connection import Database
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.database.tables import RECORD_TABLES
from lumara.adapters.database.upgrades import UPGRADES, upgrade_database
from lumara.adapters.runtime.display import paint_title_bar, use_full_resolution
from lumara.adapters.runtime.log_files import LOG_NAME, start_logging, stop_logging
from lumara.adapters.runtime.paths import (
    DATA_DIR_VARIABLE,
    DataFolderError,
    RunContext,
    RuntimePaths,
    prepare_data_folders,
    resolve_paths,
)
from lumara.adapters.runtime.settings_file import JsonSettingsStore
from lumara.adapters.runtime.system_clock import SystemClock
from lumara.engine.records import StorageError
from lumara.engine.settings import AppSettings, LoadedSettings, SettingsError, Theme
from lumara.engine.settings_editor import SettingsEditor
from lumara.smoke import OnError, SmokeTarget, UseWindow, run_smoke
from lumara.ui.errors import ErrorReporter, show_startup_problem
from lumara.ui.main_window import MainWindow
from lumara.ui.sidebar import Area
from lumara.ui.status_bar import MessageKind
from lumara.ui.theme import ThemeManager
from lumara.ui.views.home import HomeView
from lumara.ui.views.settings import SettingsView
from lumara.ui.worker import WorkerController

LOG = logging.getLogger(__name__)

# Exit code that tells the calling shell or script that everything worked.
EXIT_OK: int = 0
# The usual code for a general failure. `argparse` already uses 2 for a wrong option.
EXIT_FAILURE: int = 1
# How long each call to Tk waits for a job that calculates in Python. Windows rounds this down to
# whole milliseconds and then waits up to 15 of them, so only a value below one means no waiting.
# With Python's own value of 5 milliseconds, Settings needed 246 milliseconds to open during a job,
# and now 4. The job itself needs about 6% more time.
SWITCH_SECONDS: float = 0.0005


@dataclass(frozen=True)
class Runtime:
    """What every later part of Lumara needs from the start."""

    paths: RuntimePaths
    loaded: LoadedSettings
    storage: SqlStorage


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser.

    Returns:
        A parser for every option that `main` accepts.
    """
    parser = argparse.ArgumentParser(
        prog="lumara",
        description="Customer and document management for client-service teams.",
    )
    parser.add_argument("--version", action="store_true", help="show the version and exit")
    parser.add_argument(
        "--headless-smoke",
        action="store_true",
        help="check that this copy of Lumara works, without a window and without your data",
    )
    parser.add_argument(
        "--smoke-report",
        type=Path,
        metavar="FILE",
        help="also write the result of --headless-smoke to this file",
    )
    return parser


def start_runtime(context: RunContext) -> Runtime:
    """Prepare the data folder, load the settings, start the log, and open the database.

    Args:
        context: How this copy of Lumara was started.

    Returns:
        What the rest of Lumara needs. The log and the database stay open until `stop_runtime`.

    Raises:
        DataFolderError: If the data folder or the log in it cannot be used.
        SettingsError: If the settings file exists but cannot be read.
        StorageError: If the database cannot be used. The log is closed again in that case.
    """
    paths = resolve_paths(context)
    prepare_data_folders(paths)
    loaded = JsonSettingsStore(paths.settings_path).load()
    _start_log(paths, loaded)
    try:
        storage = _open_storage(paths.database_path)
    except StorageError:
        # The message names the folder, so the log only gets the type and place of the error.
        LOG.exception("The database cannot be used")
        stop_logging()
        raise
    return Runtime(paths, loaded, storage)


def stop_runtime(runtime: Runtime) -> None:
    """Close everything that `start_runtime` opened.

    Call this only after a normal finish, and never in a `finally` block. After an unexpected
    error, the log must stay open to record it. The database needs no closing then, because every
    finished save is already in its file.

    Args:
        runtime: What `start_runtime` returned.
    """
    runtime.storage.close()
    # Last, so that a problem with the database still reaches the log.
    stop_logging()


def _start_log(paths: RuntimePaths, loaded: LoadedSettings) -> None:
    """Open the log, and describe this start in it."""
    try:
        start_logging(paths.logs_dir, loaded.settings.log_level)
    except OSError as error:
        # Some of these Windows messages already end with a period.
        reason = (error.strerror or type(error).__name__).rstrip(".")
        raise DataFolderError(
            paths.logs_dir,
            f"The log file in it cannot be opened. Windows reported: {reason}. "
            "Close other programs that use the file, and try again.",
        ) from error
    # The log hides text, and a version is safe to show as numbers.
    major, minor, patch = map(int, __version__.split("."))
    LOG.info("Started Lumara %d.%d.%d with %s", major, minor, patch, paths.mode)
    if loaded.problems:
        LOG.warning("Stored settings that were not used: %d", len(loaded.problems))


def _open_storage(path: Path) -> SqlStorage:
    """Bring the database up to date, or create it, and return the storage that uses it."""
    clock = SystemClock()
    result = upgrade_database(path, UPGRADES, clock)
    if result.created:
        LOG.info("Created a new database")
    elif result.before != result.after:
        LOG.info("Upgraded the database from %d to %d", result.before, result.after)
    LOG.info("Opened the database with upgrade %d", result.after)
    return SqlStorage(Database(path), RECORD_TABLES, clock)


def open_window(runtime: Runtime, on_error: OnError | None = None) -> tuple[tk.Tk, MainWindow]:
    """Build the main window with everything in it.

    Args:
        runtime: What `start_runtime` returned.
        on_error: Only for the smoke test. Receives each error in a click or a timer, which the
            user would otherwise see in a message. The window works, but nobody can see it.

    Returns:
        The window for Tk, whose main loop must run next, and the same window for Lumara.

    Raises:
        Exception: Whatever went wrong. No window is left in that case.
    """
    sys.setswitchinterval(SWITCH_SECONDS)
    use_full_resolution()
    # Tk makes this name the class of the window, which other programs can see.
    root = tk.Tk(className="Lumara")
    try:
        # First, so that it also receives an error from the parts of the window.
        if on_error is None:
            ErrorReporter(root, str(runtime.paths.logs_dir / LOG_NAME)).install()
        else:
            root.report_callback_exception = lambda _kind, error, _trace: on_error(error)
            # Fully transparent, and without a button in the taskbar. Tk would not draw anything
            # in a window that is not open.
            root.attributes("-alpha", 0.0, "-toolwindow", True)
        return root, _fill_window(root, runtime)
    except BaseException:
        root.destroy()
        raise


def _fill_window(root: tk.Tk, runtime: Runtime) -> MainWindow:
    """Connect the window with the settings, the log, and the background jobs."""
    paths, loaded = runtime.paths, runtime.loaded
    themes = ThemeManager(root, paint_title_bar)
    themes.apply(loaded.settings.theme)
    editor = SettingsEditor(JsonSettingsStore(paths.settings_path), loaded.settings)

    def build_settings(parent: tk.Misc) -> SettingsView:
        """Build the area when the user opens it. The status bar exists by then."""
        return SettingsView(parent, editor, themes.apply, window.status)

    areas = [Area("home", "Home", HomeView), Area("settings", "Settings", build_settings)]
    window = MainWindow(root, areas, WorkerController(root))
    if loaded.problems:
        window.status.show(" ".join(_problem_lines(loaded)), MessageKind.WARNING)
    return window


def _problem_lines(loaded: LoadedSettings) -> list[str]:
    """Return one line for each stored setting that was not used."""
    return [f"{problem.field}: {problem.message}" for problem in loaded.problems]


def _report_failed_start(message: str) -> int:
    """Tell the user why Lumara does not start, and return the exit code.

    The finished program has no console, so the message box is the only thing that its user sees.
    """
    print(message, file=sys.stderr)
    # The message box would be blurry on a screen with a scale above 100%.
    use_full_resolution()
    show_startup_problem(message)
    # Only now, because the message box can fail too.
    stop_logging()
    return EXIT_FAILURE


def _run_window(
    root: tk.Tk, window: MainWindow, on_ready: Callable[[MainWindow], None] | None
) -> None:
    """Let the user work until the window is closed. No window is left after an error."""
    try:
        if on_ready is not None:
            # Tk puts a new window on the screen only when it handles its waiting work.
            root.update()
            on_ready(window)
        root.mainloop()
    except BaseException:
        # It may be closed already. The first error is the one that matters.
        with suppress(tk.TclError):
            root.destroy()
        raise


def main(
    argv: Sequence[str] | None = None,
    context: RunContext | None = None,
    on_ready: Callable[[MainWindow], None] | None = None,
) -> int:
    """Run Lumara until its window is closed.

    Args:
        argv: Command-line options without the program name. Defaults to `sys.argv[1:]`.
        context: How this copy of Lumara was started. Defaults to the running process.
        on_ready: Called once when the window is open. It may close the window. An error in it
            ends Lumara.

    Returns:
        The process exit code.

    Raises:
        SystemExit: With code 2 when an option is unknown, or code 0 after `--help`.
    """
    parser = build_parser()
    options = parser.parse_args(argv)
    if options.smoke_report and not options.headless_smoke:
        parser.error("--smoke-report needs --headless-smoke")
    if options.version:
        print(f"Lumara {__version__}")
        return EXIT_OK
    if options.headless_smoke:
        return _check_itself(context, options.smoke_report)
    return _run_normally(context, on_ready)


def _check_itself(context: RunContext | None, report_path: Path | None) -> int:
    """Run the smoke test, and return the exit code."""
    try:
        passed = run_smoke(partial(_prepare_smoke, context), report_path)
    except OSError as error:
        print(f"The smoke test could not write its files: {error}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK if passed else EXIT_FAILURE


def _prepare_smoke(context: RunContext | None, data_dir: Path) -> SmokeTarget:
    """Connect the smoke test with everything that only this module may use."""
    context = context or RunContext.current()
    # The chosen folder comes before every other one, so the real data stays untouched.
    environment = {**context.environment, DATA_DIR_VARIABLE: str(data_dir)}
    context = replace(context, environment=environment)
    paths = resolve_paths(context)

    def start(theme: Theme, use: UseWindow, on_error: OnError) -> None:
        """Run Lumara, and show nothing to the user."""
        JsonSettingsStore(paths.settings_path).save(AppSettings(theme=theme))
        # Closes everything after an error too. The report has the details, so no log is needed.
        with ExitStack() as cleanup:
            cleanup.callback(stop_logging)
            runtime = start_runtime(context)
            cleanup.callback(stop_runtime, runtime)
            root, window = open_window(runtime, on_error)
            _run_window(root, window, use)

    return SmokeTarget(start, paths.assets_dir, paths.logs_dir / LOG_NAME, paths.database_path)


def _run_normally(context: RunContext | None, on_ready: Callable[[MainWindow], None] | None) -> int:
    """Open the window, tell the user about every problem, and return the exit code."""
    try:
        runtime = start_runtime(context or RunContext.current())
    except (DataFolderError, SettingsError, StorageError) as error:
        return _report_failed_start(str(error))
    except Exception as error:
        LOG.exception("Lumara could not start")
        # The log may not exist yet, so support needs the kind of error from the user.
        return _report_failed_start(
            f"Something unexpected went wrong ({type(error).__name__}). Restart the computer, "
            "and try again. If it happens again, tell your support what this message says."
        )
    for line in _problem_lines(runtime.loaded):
        print(line, file=sys.stderr)
    try:
        root, window = open_window(runtime)
    except Exception:
        LOG.exception("The window could not be opened")
        runtime.storage.close()
        return _report_failed_start(
            "The window could not be opened. Technical details for support are in this file:\n"
            f"{runtime.paths.logs_dir / LOG_NAME}"
        )
    _run_window(root, window, on_ready)
    stop_runtime(runtime)
    return EXIT_OK
