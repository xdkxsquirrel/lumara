"""Composition root: reads the command line and connects the layers.

This is the only module allowed to import `lumara.adapters`. Later milestones resolve the
data folders, open the database, and start the main window from here.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from lumara import __version__

# Exit code that tells the calling shell or script that everything worked.
EXIT_OK: int = 0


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


def main(argv: Sequence[str] | None = None) -> int:
    """Run Lumara.

    Args:
        argv: Command-line options without the program name. Defaults to `sys.argv[1:]`.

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
    # There is no window yet, so show the available options. Milestone 4 opens the window here.
    parser.print_help()
    return EXIT_OK
