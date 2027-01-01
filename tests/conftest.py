"""Protects real customer data from every test, and provides a window to those that need one."""

from __future__ import annotations

import gc
import tkinter as tk
from collections.abc import Iterator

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


@pytest.fixture
def tk_root(hidden_desktop: None) -> Iterator[tk.Tk]:
    """Return a hidden main window that is destroyed after the test."""
    # As in the real program. Windows would otherwise blur the window on a screen with 125%
    # scaling, and a test could not see the color of a thin line.
    use_full_resolution()
    # The name of the program becomes the class of the window, so a test also finds code that
    # expects the class "Tk".
    root = tk.Tk(className="Lumara")
    root.withdraw()
    yield root
    root.destroy()
    # Old Tkinter variables must be cleaned up here. A background thread of a later test could
    # otherwise do it, and would fail because it is not the thread of the window.
    gc.collect()
