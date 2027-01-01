"""Checks Home and Settings in a real main window."""

from __future__ import annotations

import logging
import tkinter as tk
from collections.abc import Iterator
from tkinter import ttk

import pytest

from fakes import MemorySettings
from lumara import __version__
from lumara.engine.settings import AppSettings, LogLevel, SettingsProblem, Theme
from lumara.engine.settings_editor import SettingsEditor
from lumara.ui.main_window import MainWindow
from lumara.ui.palettes import PALETTES
from lumara.ui.sidebar import Area
from lumara.ui.theme import ThemeManager
from lumara.ui.views.home import HomeView
from lumara.ui.views.settings import SettingsView
from lumara.ui.worker import WorkerController


class Lumara:
    """A main window with both areas, and settings in memory."""

    def __init__(self, root: tk.Tk, theme: Theme = Theme.LIGHT) -> None:
        """Open the window."""
        self.root = root
        self.store = MemorySettings(AppSettings(LogLevel.INFO, theme))
        self.editor = SettingsEditor(self.store, self.store.stored)
        self.themes = ThemeManager(root, lambda *_: None)
        self.themes.apply(theme)
        # The stored theme at the moment when each new one was applied.
        self.applied: list[tuple[Theme, Theme]] = []
        areas = [Area("home", "Home", HomeView), Area("settings", "Settings", self.build_settings)]
        self.window = MainWindow(root, areas, WorkerController(root))
        root.update()
        root.nametowidget(root.tk.call("focus", "-lastfor", ".")).focus_force()
        root.update()

    def build_settings(self, parent: tk.Misc) -> SettingsView:
        """Build the area in which the user changes the theme."""
        return SettingsView(parent, self.editor, self.apply, self.window.status)

    def open_settings(self) -> None:
        """Show the area in which the user changes the theme."""
        self.window.show_area("settings")
        self.root.update()

    def apply(self, theme: Theme) -> None:
        """Change the colors, and remember what was stored by then."""
        self.applied.append((theme, self.store.stored.theme))
        self.themes.apply(theme)

    def widgets(self, parent: tk.Misc, kind: type[tk.Widget]) -> list[tk.Widget]:
        """Return all visible widgets of a kind inside another widget."""
        found = []
        for child in parent.winfo_children():
            if isinstance(child, kind) and child.winfo_viewable():
                found.append(child)
            found += self.widgets(child, kind)
        return found

    def texts(self, parent: tk.Misc) -> list[str]:
        """Return the text of every label inside a widget."""
        labels = self.widgets(parent, ttk.Label)
        return [str(label.cget("text")) for label in labels if label.cget("text")]

    def choices(self) -> dict[str, bool]:
        """Return the themes on the screen, and which one is selected."""
        buttons = self.widgets(self.window.tabs, ttk.Radiobutton)
        return {str(b.cget("text")): b.instate(["selected"]) for b in buttons}  # type: ignore[attr-defined]

    def click(self, text: str) -> None:
        """Click on a theme with the mouse."""
        buttons = self.widgets(self.window.tabs, ttk.Radiobutton)
        (button,) = (b for b in buttons if b.cget("text") == text)
        for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>", "<Leave>"):
            button.event_generate(event, x=5, y=5)
        self.root.update()

    def press(self, *keys: str) -> None:
        """Press keys in the widget that has the keyboard focus."""
        for key in keys:
            focus = self.root.focus_get()
            assert focus is not None, "the test window has lost the keyboard focus"
            focus.event_generate(key)
            self.root.update()

    def is_dark(self) -> bool:
        """Return True if the window has the colors of the dark theme."""
        color = ttk.Style(self.root).lookup("TFrame", "background")
        assert color in {palette.canvas for palette in PALETTES.values()}
        return bool(color == PALETTES[Theme.DARK].canvas)


@pytest.fixture
def lumara(tk_root: tk.Tk) -> Iterator[Lumara]:
    """Return an open window. An error in a click or a key press fails the test."""
    errors: list[BaseException] = []
    tk_root.report_callback_exception = lambda _kind, error, _trace: errors.append(error)
    yield Lumara(tk_root)
    assert errors == []


def test_home_shows_the_version(lumara: Lumara) -> None:
    """Support needs the version, and nothing may look like a real customer."""
    expected = ["Lumara", f"Version {__version__}", "There are no customers yet."]
    assert lumara.texts(lumara.window.tabs) == expected


@pytest.mark.parametrize("theme", Theme)
def test_current_theme_is_selected(theme: Theme, tk_root: tk.Tk) -> None:
    """Each theme has a name for the user."""
    lumara = Lumara(tk_root, theme)
    lumara.open_settings()
    (group,) = lumara.widgets(lumara.window.tabs, ttk.Labelframe)
    assert group.cget("text") == "Theme"
    assert lumara.choices() == {"Light": theme is Theme.LIGHT, "Dark": theme is Theme.DARK}
    assert lumara.applied == []


def test_choice_is_saved_and_then_applied(lumara: Lumara) -> None:
    """The open window changes at once, and the next start uses the same theme."""
    lumara.open_settings()
    for name, theme in (("Dark", Theme.DARK), ("Light", Theme.LIGHT)):
        lumara.click(name)
        assert lumara.store.stored.theme is theme
        assert lumara.applied[-1] == (theme, theme)
        assert lumara.is_dark() is (theme is Theme.DARK)
        assert lumara.choices()[name]
        assert lumara.texts(lumara.window.status) == ["Done", f"The {theme.value} theme is saved."]
    assert len(lumara.applied) == 2


@pytest.mark.parametrize("failure", ["load_error", "save_error"])
def test_choice_that_cannot_be_saved(
    failure: str, lumara: Lumara, caplog: pytest.LogCaptureFixture
) -> None:
    """Nothing changes, and the user reads why. The same choice can work a moment later."""
    lumara.open_settings()
    setattr(lumara.store, failure, "The file is in use. Close other programs.")
    with caplog.at_level(logging.ERROR):
        lumara.click("Dark")
    assert lumara.choices() == {"Light": True, "Dark": False}
    assert not lumara.is_dark()
    assert lumara.applied == []
    status = lumara.texts(lumara.window.status)
    assert status == ["Error", "The file is in use. Close other programs."]
    assert [record.getMessage() for record in caplog.records] == ["The theme could not be saved"]
    setattr(lumara.store, failure, "")
    lumara.click("Dark")
    assert lumara.choices() == {"Light": False, "Dark": True}
    assert lumara.is_dark()
    assert lumara.texts(lumara.window.status) == ["Done", "The dark theme is saved."]


def test_problem_with_another_setting(lumara: Lumara) -> None:
    """A setting was replaced with its default, and the user must hear about it."""
    lumara.open_settings()
    lumara.store.problems = (
        SettingsProblem("log_level", "The value is not allowed."),
        SettingsProblem("other", "Another problem."),
    )
    lumara.click("Dark")
    assert lumara.is_dark()
    assert lumara.texts(lumara.window.status) == [
        "Warning",
        "The dark theme is saved. log_level: The value is not allowed. other: Another problem.",
    ]


def test_everything_with_the_keyboard(lumara: Lumara) -> None:
    """From Home to Settings, to the other theme, and back to Home."""
    lumara.press("<Down>", "<Return>", "<Tab>")
    for _ in range(10):
        if isinstance(lumara.root.focus_get(), ttk.Radiobutton):
            break
        lumara.press("<Tab>")
    lumara.press("<Down>", "<space>")
    assert lumara.choices() == {"Light": False, "Dark": True}
    assert lumara.is_dark()
    lumara.press("<Up>", "<space>")
    assert lumara.choices() == {"Light": True, "Dark": False}
    assert not lumara.is_dark()
    for _ in range(10):
        if str(lumara.root.focus_get()).startswith(".!sidebar."):
            break
        lumara.press("<Tab>")
    lumara.press("<Up>", "<Return>")
    assert "There are no customers yet." in lumara.texts(lumara.window.tabs)
