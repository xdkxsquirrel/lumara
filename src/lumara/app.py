"""Composition root: reads the command line and connects the layers.

This is the only module allowed to import `lumara.adapters`. Milestone 4 opens the main window
from here.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lumara import __version__
from lumara.adapters.database.connection import Database
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.database.tables import RECORD_TABLES
from lumara.adapters.database.upgrades import UPGRADES, upgrade_database
from lumara.adapters.runtime.log_files import start_logging, stop_logging
from lumara.adapters.runtime.paths import (
    DataFolderError,
    RunContext,
    RuntimePaths,
    prepare_data_folders,
    resolve_paths,
)
from lumara.adapters.runtime.settings_file import JsonSettingsStore
from lumara.adapters.runtime.system_clock import SystemClock
from lumara.engine.records import StorageError
from lumara.engine.settings import LoadedSettings, SettingsError

LOG = logging.getLogger(__name__)

# Exit code that tells the calling shell or script that everything worked.
EXIT_OK: int = 0
# The usual code for a general failure. `argparse` already uses 2 for a wrong option.
EXIT_FAILURE: int = 1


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


def main(argv: Sequence[str] | None = None, context: RunContext | None = None) -> int:
    """Run Lumara.

    Args:
        argv: Command-line options without the program name. Defaults to `sys.argv[1:]`.
        context: How this copy of Lumara was started. Defaults to the running process.

    Returns:
        The process exit code.

    Raises:
        SystemExit: With code 2 when an option is unknown, or code 0 after `--help`.
    """
    parser = build_parser()
    options = parser.parse_args(argv)
    if options.version:
        print(f"Lumara {__version__}")
        return EXIT_OK
    try:
        runtime = start_runtime(context or RunContext.current())
    except (DataFolderError, SettingsError, StorageError) as error:
        print(error, file=sys.stderr)
        return EXIT_FAILURE
    for problem in runtime.loaded.problems:
        print(f"{problem.field}: {problem.message}", file=sys.stderr)
    # There is no window yet, so show the available options. Milestone 4 opens the window here.
    parser.print_help()
    stop_runtime(runtime)
    return EXIT_OK
