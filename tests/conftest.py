"""Protects real customer data from every test, and provides a window to those that need one."""

from __future__ import annotations

import gc
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from contextlib import suppress

import pytest

from hidden_desktop import use_hidden_desktop
from lumara.adapters.runtime.display import use_full_resolution
from lumara.adapters.runtime.paths import DATA_DIR_VARIABLE


@pytest.fixture(autouse=True)
def temporary_data_folder(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Give each test, and every program it starts, its own empty data folder.

    It is not inside the test's own `tmp_path`, whose content many tests check.
    """
    monkeypatch.setenv(DATA_DIR_VARIABLE, str(tmp_path_factory.mktemp("lumara-data")))


@pytest.fixture(scope="session")
def hidden_desktop() -> None:
    """Open the windows of all tests where they disturb nobody."""
    use_hidden_desktop()


def open_main_window() -> tk.Tk:
    """Return a new main window, and try again if Tk cannot read its own files.

    Each window reads dozens of files of the Python installation. On GitHub, Windows has refused
    one of them for a moment, and the next test could read it again.
    """
    # Two more tries. A file that is really missing still fails the test.
    for pause_seconds in (0.5, 2.0):
        try:
            # The name of the program becomes the class of the window, so a test also finds code
            # that expects the class "Tk".
            return tk.Tk(className="Lumara")
        except tk.TclError as error:
            if "Can't find a usable" not in str(error):
                raise
        time.sleep(pause_seconds)
    return tk.Tk(className="Lumara")


@pytest.fixture
def tk_root(hidden_desktop: None) -> Iterator[tk.Tk]:
    """Return a hidden main window that is destroyed after the test."""
    # As in the real program. Windows would otherwise blur the window on a screen with 125%
    # scaling, and a test could not see the color of a thin line.
    use_full_resolution()
    root = open_main_window()
    root.withdraw()
    yield root
    # A test may have closed the window already.
    with suppress(tk.TclError):
        root.destroy()
    # Old Tkinter variables must be cleaned up here. A background thread of a later test could
    # otherwise do it, and would fail because it is not the thread of the window.
    gc.collect()


@pytest.fixture
def set_scale(tk_root: tk.Tk) -> Iterator[Callable[[float], None]]:
    """Return a function that changes the scale of the screen, for example to 1.5 for 150%.

    Tk keeps the scale for every later window of the program, so this puts it back after the test.
    """
    before = tk_root.tk.call("tk", "scaling")
    # Tk counts in points, with 72 in an inch, and Windows calls 96 pixels in an inch 100%.
    yield lambda scale: tk_root.tk.call("tk", "scaling", scale * 96 / 72)
    tk_root.tk.call("tk", "scaling", before)
