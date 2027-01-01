"""Gives every widget the colors of the chosen theme, and can change them at any time.

A screen needs no color of its own in most cases. One that draws with other colors, for example on
a `Canvas`, takes them from `ThemeManager.palette`. It draws after both `<Map>` and
`<<ThemeChanged>>`, because Tk does not send the second one to a widget that was never shown.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterator
from tkinter import font, ttk

from lumara.engine.settings import Theme
from lumara.ui.palettes import PALETTES, Palette
from lumara.ui.styles import CLASSIC_DEFAULTS, Sizes, classic_options, ttk_styles
from lumara.ui.window_styles import window_styles

# The screen resolution that Windows calls 100%, in pixels per inch.
_NORMAL_RESOLUTION = 96


class ThemeManager:
    """Applies a theme to all windows of the program, also to those that open later.

    Args:
        root: The main window.
        paint_title_bar: Makes the title bar of a window dark or light. Receives the number of the
            window from `wm_frame()`, and whether the title bar is dark.
    """

    def __init__(self, root: tk.Tk, paint_title_bar: Callable[[int, bool], None]) -> None:
        self._root = root
        self._paint_title_bar = paint_title_bar
        self._style = ttk.Style(root)
        self._theme = Theme.LIGHT
        for name, value in CLASSIC_DEFAULTS.items():
            root.option_add(f"*{name}", value)
        # Windows gives a window a new number when it changes its kind, and then forgets the color
        # of the title bar. Tkinter reports each new one with this event. The name of the program
        # is the class of the main window, and all others have the class Toplevel.
        for window_class in (root.winfo_class(), "Toplevel"):
            root.bind_class(window_class, "<Map>", self._on_map, add="+")

    @property
    def palette(self) -> Palette:
        """The colors of the current theme."""
        return PALETTES[self._theme]

    def apply(self, theme: Theme) -> None:
        """Change all colors, and take the sizes from the screen and the Windows text settings.

        Args:
            theme: The theme to use from now on.
        """
        self._theme = theme
        name = f"lumara-{theme.value}"
        # clam is the only theme of Tk that draws everything itself and lets every color change.
        if name not in self._style.theme_names():
            self._style.theme_create(name, parent="clam")
        sizes = self._sizes()
        styles = ttk_styles(self.palette, sizes)
        styles.update(window_styles(self.palette, sizes, self._bold_font()))
        self._style.theme_settings(name, styles)
        self._style.theme_use(name)
        self._recolor_classic_widgets()

    def _sizes(self) -> Sizes:
        """Measure the screen and the normal font."""
        line_height = font.nametofont("TkDefaultFont", self._root).metrics("linespace")
        return Sizes(self._root.winfo_fpixels("1i") / _NORMAL_RESOLUTION, line_height)

    def _bold_font(self) -> tuple[str, int, str]:
        """Return the normal font in bold."""
        normal = font.nametofont("TkDefaultFont", self._root)
        return str(normal.cget("family")), int(normal.cget("size")), "bold"

    def _recolor_classic_widgets(self) -> None:
        """Change the widgets that do not follow a ttk theme, and set the colors of later ones."""
        classes = classic_options(self.palette)
        for widget_class, options in classes.items():
            for name, color in options.items():
                self._root.option_add(f"*{widget_class}.{name}", color)
        for path in self._all_widgets("."):
            widget_class = str(self._root.tk.call("winfo", "class", path))
            if widget_class not in classes and self._is_window(path):
                # The main window, and windows with a class of their own.
                widget_class = "Toplevel"
            for name, color in classes.get(widget_class, {}).items():
                self._root.tk.call(path, "configure", f"-{name.lower()}", color)
            if widget_class == "Toplevel":
                self._paint(path)

    def _all_widgets(self, path: str) -> Iterator[str]:
        """Yield the name of a widget and of everything inside it.

        This asks Tk instead of using `winfo_children`, which does not know the list that opens
        below a `Combobox`.
        """
        yield path
        for child in self._root.tk.splitlist(self._root.tk.call("winfo", "children", path)):
            yield from self._all_widgets(str(child))

    def _is_window(self, path: str) -> bool:
        """Return True for a window of its own, and not a widget inside one."""
        return str(self._root.tk.call("winfo", "toplevel", path)) == path

    def _on_map(self, event: tk.Event[tk.Misc]) -> None:
        """Color the title bar of a window that has just appeared."""
        self._paint(str(event.widget))

    def _paint(self, path: str) -> None:
        """Color the title bar of one window."""
        window_id = int(str(self._root.tk.call("wm", "frame", path)), 16)
        self._paint_title_bar(window_id, self._theme is Theme.DARK)
