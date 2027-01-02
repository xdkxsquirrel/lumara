"""Protects real customer data from every test, and provides a window to those that need one."""

from __future__ import annotations

import gc
import sys
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from contextlib import suppress
from tkinter import messagebox

import pytest

from hidden_desktop import use_hidden_desktop
from lumara.adapters.runtime.display import use_full_resolution
from lumara.adapters.runtime.paths import DATA_DIR_VARIABLE

# Far longer than any test lets a window work, and short enough to wait for once.
FORGOTTEN_SECONDS = 20.0


@pytest.fixture(autouse=True)
def temporary_data_folder(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Give each test, and every program it starts, its own empty data folder.

    It is not inside the test's own `tmp_path`, whose content many tests check.
    """
    monkeypatch.setenv(DATA_DIR_VARIABLE, str(tmp_path_factory.mktemp("lumara-data")))


@pytest.fixture(autouse=True)
def message_boxes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Replace the message box of Windows, which waits for a click, and return what it got."""
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(messagebox, "showerror", lambda title, text: shown.append((title, text)))
    return shown


@pytest.fixture(autouse=True)
def close_forgotten_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Close a window that a test has left open, and fail the test instead of waiting forever."""
    original = tk.Misc.mainloop

    def mainloop(window: tk.Misc, threshold: int = 0) -> None:
        """Let the window work, but not without an end."""
        try:
            window.winfo_exists()
        except tk.TclError:
            # The window is closed already. Tk would still wait for every other main window, such
            # as one that an earlier test has left open.
            return
        forgotten: list[bool] = []

        def give_up() -> None:
            """End the main loop, which works even if other windows are open."""
            forgotten.append(True)
            window.quit()

        timer = window.after(round(FORGOTTEN_SECONDS * 1000), give_up)
        try:
            original(window, threshold)
        finally:
            with suppress(tk.TclError):
                window.after_cancel(timer)
        if forgotten:
            with suppress(tk.TclError):
                window.winfo_toplevel().destroy()
            pytest.fail(f"A window was still open after {FORGOTTEN_SECONDS} seconds")

    monkeypatch.setattr(tk.Misc, "mainloop", mainloop)


@pytest.fixture(autouse=True)
def restore_switch_interval() -> Iterator[None]:
    """Undo what `main` changes for the whole program, so that the order of tests never matters."""
    before = sys.getswitchinterval()
    yield
    sys.setswitchinterval(before)


@pytest.fixture(scope="session")
def hidden_desktop() -> None:
    """Open the windows of all tests where they disturb nobody."""
    use_hidden_desktop()


def open_main_window() -> tk.Tk:
    """Return a new main window, and try again if Tk cannot read its own files.

    Each window reads dozens of files of the Python installation. With pytest's `--capture=fd`, Tk
    sometimes does not find one of them. `pyproject.toml` chooses another way for this reason, but
    someone can still ask for the old one.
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
