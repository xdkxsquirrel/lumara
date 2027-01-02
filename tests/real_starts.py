"""Starts Lumara in tests, as a part of the test or as a program of its own."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from lumara.adapters.runtime.paths import DATA_DIR_VARIABLE
from lumara.ui.main_window import MainWindow

# A start takes about a second. This leaves room for a busy CI machine, and a program that never
# ends still fails its test.
LAUNCH_TIMEOUT_SECONDS = 30
# A start without it writes a warning to the log.
ICON = Path(__file__).parents[1] / "packaging" / "assets" / "lumara.ico"
# The beginning of every script that opens a window. Nobody can close a message box on the hidden
# desktop, so the script prints its text and goes on.
HIDDEN_START = f"""
import sys
sys.path.insert(0, {str(Path(__file__).parent)!r})
from hidden_desktop import use_hidden_desktop
use_hidden_desktop()
from tkinter import messagebox
messagebox.showerror = lambda title, text: print(title, text, sep=": ")
from lumara import app
"""


def close_window(window: MainWindow) -> None:
    """Close the window as soon as it is open. Pass this to `main` as `on_ready`."""
    window.close()


def environment_for(data_dir: Path) -> dict[str, str]:
    """Return the environment of a program that uses this data folder."""
    return {**os.environ, DATA_DIR_VARIABLE: str(data_dir)}


def run_script(data_dir: Path, script: str) -> subprocess.CompletedProcess[str]:
    """Run a script after `HIDDEN_START`, and return its output."""
    return subprocess.run(
        [sys.executable, "-c", HIDDEN_START + script],
        env=environment_for(data_dir),
        capture_output=True,
        text=True,
        timeout=LAUNCH_TIMEOUT_SECONDS,
        check=False,
    )
