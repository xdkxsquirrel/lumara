"""Checks the calls to Windows that make the window look right."""

from __future__ import annotations

import ctypes
import logging
import subprocess
import sys
import tkinter as tk
from types import SimpleNamespace

import pytest

from lumara.adapters.runtime import display
from lumara.adapters.runtime.display import paint_title_bar, use_full_resolution
from window_pixels import show_unseen

# DWMWA_USE_IMMERSIVE_DARK_MODE
DARK_TITLE_BAR = 20

RESOLUTION_PROGRAM = """
import ctypes, logging
from lumara.adapters.runtime.display import use_full_resolution

logging.basicConfig(level=logging.DEBUG)
use_full_resolution()
use_full_resolution()
awareness = ctypes.c_int(-1)
ctypes.WinDLL("shcore").GetProcessDpiAwareness(None, ctypes.byref(awareness))
print(awareness.value)
"""


def test_program_uses_the_full_resolution() -> None:
    """Windows allows the setting once for each program, so this needs a program of its own."""
    command = [sys.executable, "-c", RESOLUTION_PROGRAM]
    # Generous, because a busy GitHub machine can be slow.
    result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    assert (result.returncode, result.stdout, result.stderr) == (0, "1\n", "")


@pytest.mark.parametrize(
    ("result", "messages"),
    [
        (0, []),
        # E_ACCESSDENIED: the .exe or an earlier call has already made the setting.
        (-2147024891, []),
        # E_INVALIDARG
        (-2147024809, ["Windows did not accept the setting for the screen scale: -2147024809"]),
    ],
    ids=["accepted", "already-set", "refused"],
)
def test_answer_of_windows(
    result: int,
    messages: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only a real problem reaches the log, and nothing stops Lumara."""
    values: list[int] = []

    def set_awareness(value: int) -> int:
        """Answer like Windows."""
        values.append(value)
        return result

    library = SimpleNamespace(SetProcessDpiAwareness=set_awareness)
    monkeypatch.setattr(display, "_open_library", lambda name: library)
    caplog.set_level(logging.DEBUG)
    use_full_resolution()
    assert values == [1]
    assert [record.getMessage() for record in caplog.records] == messages


@pytest.mark.parametrize("missing", ["library", "function"])
def test_older_windows_version(missing: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The window looks a little worse there, but it opens."""

    def open_library(name: str) -> object:
        """Answer like a Windows version without these settings."""
        if missing == "library":
            raise FileNotFoundError(name)
        return SimpleNamespace()

    monkeypatch.setattr(display, "_open_library", open_library)
    use_full_resolution()
    paint_title_bar(1, True)


def test_title_bar_of_a_real_window(tk_root: tk.Tk) -> None:
    """Windows itself says which color the title bar has."""
    show_unseen(tk_root)
    window = ctypes.c_void_p(int(tk_root.wm_frame(), 16))
    for dark in (True, False, True):
        paint_title_bar(int(tk_root.wm_frame(), 16), dark)
        value = ctypes.c_int(-1)
        answer = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
            window, DARK_TITLE_BAR, ctypes.byref(value), ctypes.sizeof(value)
        )
        assert (answer, value.value) == (0, int(dark))


def test_window_that_is_already_closed() -> None:
    """The number of a window can be out of date for a moment."""
    paint_title_bar(0, True)
