"""The list of areas at the left side of the main window."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from tkinter import ttk

# Keeps the sidebar from looking like a narrow strip while all titles are short.
_MIN_LETTERS = 16
# Some letters are wider than the average that Tk uses for the width of a button.
_EXTRA_LETTERS = 2
# Points grow with the scale of the screen.
_MARK_WIDTH = "3p"
_TOP_SPACE = "6p"


@dataclass(frozen=True)
class Area:
    """A part of Lumara that the user can choose in the sidebar.

    Attributes:
        key: The name of the area in the code.
        title: The name of the area for the user.
        build: Makes the page in the widget that it receives, when the area is first shown.
    """

    key: str
    title: str
    build: Callable[[tk.Misc], ttk.Frame]


@dataclass(frozen=True)
class _Row:
    """An area in the sidebar. The mark is a bar that gets a color when the area is selected."""

    mark: ttk.Frame
    button: ttk.Button


class Sidebar(ttk.Frame):
    """Lists all areas. Up and Down go through them, and Enter or a click selects one.

    Args:
        parent: The widget that holds the sidebar.
        areas: The areas from top to bottom.
        on_select: Receives the key of the area that the user wants to see. It calls `select`
            when the area is really visible.
    """

    def __init__(
        self, parent: tk.Misc, areas: Sequence[Area], on_select: Callable[[str], object]
    ) -> None:
        super().__init__(parent, style="Sidebar.TFrame", padding=(0, _TOP_SPACE))
        self.columnconfigure(1, weight=1)
        # Every row has the same width. The sidebar would otherwise change its own width whenever
        # another title becomes bold.
        letters = max(_MIN_LETTERS, *(len(area.title) + _EXTRA_LETTERS for area in areas))
        self._rows: dict[str, _Row] = {}
        for index, area in enumerate(areas):
            mark = ttk.Frame(self, style="Sidebar.TFrame", width=_MARK_WIDTH)
            mark.grid(row=index, column=0, sticky="ns")
            command = partial(on_select, area.key)
            button = ttk.Button(
                self, text=area.title, width=letters, style="Area.TButton", command=command
            )
            button.grid(row=index, column=1, sticky="ew")
            button.bind("<Up>", partial(self._move, index - 1))
            button.bind("<Down>", partial(self._move, index + 1))
            button.bind("<Return>", lambda event: event.widget.invoke())
            self._rows[area.key] = _Row(mark, button)

    def select(self, key: str) -> None:
        """Mark an area as the selected one. This does not call `on_select`."""
        for other, row in self._rows.items():
            is_selected = other == key
            row.mark.configure(style="Mark.TFrame" if is_selected else "Sidebar.TFrame")
            row.button.configure(
                style="Selected.Area.TButton" if is_selected else "Area.TButton",
                # The Tab key stops only once in the whole list, at the selected area.
                takefocus=is_selected,
            )
        # After a click, the arrow keys go on from the new area.
        if str(self.tk.call("focus")).startswith(f"{self}."):
            self.focus_selected(key)

    def focus_selected(self, key: str) -> None:
        """Move the keyboard focus to an area."""
        self._rows[key].button.focus_set()

    def _move(self, index: int, _event: object) -> None:
        """Move the keyboard focus to another row, and stop at both ends of the list."""
        buttons = [row.button for row in self._rows.values()]
        if 0 <= index < len(buttons):
            buttons[index].focus_set()
