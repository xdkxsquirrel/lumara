"""Composition root: reads the command line and connects the layers.

This is the only module allowed to import `lumara.adapters`. Later milestones open the
database and start the main window from here.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from lumara import __version__
from lumara.adapters.runtime.log_files import start_logging, stop_logging
from lumara.adapters.runtime.paths import (
    DataFolderError,
    RunContext,
    RuntimePaths,
    prepare_data_folders,
    resolve_paths,
)
from lumara.adapters.runtime.settings_file import JsonSettingsStore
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
    """Prepare the data folder, load the settings, and start the log.

    Args:
        context: How this copy of Lumara was started.

    Returns:
        The folders and settings to use. The log stays open until `stop_logging`.

    Raises:
        DataFolderError: If the data folder or the log in it cannot be used.
        SettingsError: If the settings file exists but cannot be read.
    """
    paths = resolve_paths(context)
    prepare_data_folders(paths)
    loaded = JsonSettingsStore(paths.settings_path).load()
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
    return Runtime(paths, loaded)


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
    except (DataFolderError, SettingsError) as error:
        print(error, file=sys.stderr)
        return EXIT_FAILURE
    for problem in runtime.loaded.problems:
        print(f"{problem.field}: {problem.message}", file=sys.stderr)
    # There is no window yet, so show the available options. Milestone 4 opens the window here.
    parser.print_help()
    # Not in a `finally` block. After an unexpected error, the log must stay open to record it.
    stop_logging()
    return EXIT_OK
