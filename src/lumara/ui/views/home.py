"""The first area that the user sees. Milestone 23 replaces it with an overview of the day."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from lumara import __version__

# Points grow with the scale of the screen.
_PAGE_SPACE = "18p"
_LINE_SPACE = "12p"


class HomeView(ttk.Frame):
    """Shows the name and the version of Lumara.

    Args:
        parent: The widget that holds the area.
    """

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=_PAGE_SPACE)
        ttk.Label(self, text="Lumara", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self, text=f"Version {__version__}", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(self, text="There are no customers yet.").pack(anchor="w", pady=_LINE_SPACE)
