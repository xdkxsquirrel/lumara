"""The area in which the user changes the settings for this computer."""

from __future__ import annotations

import logging
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from lumara.engine.settings import SettingsError, Theme
from lumara.engine.settings_editor import SettingsEditor
from lumara.ui.status_bar import MessageKind, StatusBar

LOG = logging.getLogger(__name__)

# Points grow with the scale of the screen.
_PAGE_SPACE = "18p"
_GROUP_SPACE = "9p"
_CHOICE_SPACE = "3p"
_TITLES = {Theme.LIGHT: "Light", Theme.DARK: "Dark"}


class SettingsView(ttk.Frame):
    """Lets the user choose the theme. A choice is saved and applied at once.

    Args:
        parent: The widget that holds the area.
        editor: Saves the settings.
        on_theme: Changes the colors of the open window.
        status: Tells the user what happened.
    """

    def __init__(
        self,
        parent: tk.Misc,
        editor: SettingsEditor,
        on_theme: Callable[[Theme], None],
        status: StatusBar,
    ) -> None:
        super().__init__(parent, padding=_PAGE_SPACE)
        self._editor = editor
        self._on_theme = on_theme
        self._status = status
        self._choice = tk.StringVar(self, editor.settings.theme.value)
        group = ttk.Labelframe(self, text="Theme", padding=_GROUP_SPACE)
        group.pack(anchor="w")
        for theme in Theme:
            ttk.Radiobutton(
                group,
                text=_TITLES[theme],
                value=theme.value,
                variable=self._choice,
                command=self._change_theme,
            ).pack(anchor="w", pady=_CHOICE_SPACE)

    def _change_theme(self) -> None:
        """Save the choice and then apply it, or go back to the one before."""
        theme = Theme(self._choice.get())
        try:
            loaded = self._editor.change_theme(theme)
        except SettingsError as error:
            # The log hides the message, because it names a folder of the user.
            LOG.exception("The theme could not be saved")
            self._choice.set(self._editor.settings.theme.value)
            self._status.show(str(error), MessageKind.ERROR)
            return
        self._on_theme(theme)
        message = f"The {_TITLES[theme].lower()} theme is saved."
        kind = MessageKind.SUCCESS
        for problem in loaded.problems:
            message += f" {problem.field}: {problem.message}"
            kind = MessageKind.WARNING
        self._status.show(message, kind)
