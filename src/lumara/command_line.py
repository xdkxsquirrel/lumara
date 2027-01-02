"""Reads the options that Lumara was started with."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Options:
    """What the user or a script wants from this start.

    Attributes:
        version: Only show the version.
        headless_smoke: Only check that this copy of Lumara works.
        smoke_report: The file for the result of that check, if there should be one.
    """

    version: bool
    headless_smoke: bool
    smoke_report: Path | None


def read_options(arguments: Sequence[str] | None = None) -> Options:
    """Return the options.

    Args:
        arguments: The command line without the program name. Defaults to `sys.argv[1:]`.

    Raises:
        SystemExit: With code 2 when an option is unknown or does not fit the others, or code 0
            after `--help`.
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
    given = parser.parse_args(arguments)
    if given.smoke_report and not given.headless_smoke:
        parser.error("--smoke-report needs --headless-smoke")
    return Options(given.version, given.headless_smoke, given.smoke_report)
