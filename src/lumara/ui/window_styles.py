"""The styles of the sidebar, the status bar, and titles.

`styles.py` has the styles of the normal widgets.
"""

from __future__ import annotations

from lumara.ui.palettes import Palette
from lumara.ui.styles import Sizes, StyleSettings, mix

# How far a row moves toward another color. Clearly visible, but the text stays readable.
_HOVER_SHARE = 0.08
_PRESSED_SHARE = 0.18
_SELECTED_SHARE = 0.14
# The same as the other lines in `styles.py`.
_LINE_SHARE = 0.16
# Clearly larger than normal text, and still small enough for a long name in a small window.
_TITLE_SCALE = 1.6


def window_styles(palette: Palette, sizes: Sizes, bold_font: tuple[str, int, str]) -> StyleSettings:
    """Return the settings of the styles that have a name of their own.

    Args:
        palette: The colors of the theme.
        sizes: The sizes of the screen and the normal font.
        bold_font: The normal font in bold.
    """
    styles: StyleSettings = {
        "Sidebar.TFrame": {"configure": {"background": palette.surface}},
        # Tk draws a ttk.Separator in two shades, and one of them is darker than all other lines.
        "Line.TFrame": {
            "configure": {"background": mix(palette.canvas, palette.text, _LINE_SHARE)}
        },
        # The bar beside the selected area.
        "Mark.TFrame": {"configure": {"background": palette.accent}},
        "Area.TButton": _row(palette, sizes, palette.surface),
        "Selected.Area.TButton": _row(
            palette, sizes, mix(palette.surface, palette.accent, _SELECTED_SHARE)
        ),
    }
    styles["Selected.Area.TButton"]["configure"]["font"] = bold_font
    family, size, weight = bold_font
    title_font = (family, round(size * _TITLE_SCALE), weight)
    styles["Title.TLabel"] = {"configure": {"font": title_font}}
    styles["Muted.TLabel"] = {"configure": {"foreground": palette.muted_text}}
    words = {
        "Info": palette.link,
        "Success": palette.success,
        "Warning": palette.warning,
        "Error": palette.error,
    }
    for name, color in words.items():
        styles[f"{name}.TLabel"] = {"configure": {"foreground": color, "font": bold_font}}
    return styles


def _row(palette: Palette, sizes: Sizes, color: str) -> StyleSettings:
    """Return the settings of a row in the sidebar. It is a button without an edge."""
    return {
        "configure": {
            "background": color,
            "foreground": palette.text,
            "focuscolor": palette.text,
            "relief": "flat",
            "borderwidth": 0,
            "anchor": "w",
            "padding": (sizes.pixels(10), sizes.pixels(6)),
        },
        "map": {
            "background": [
                ("pressed", mix(color, palette.text, _PRESSED_SHARE)),
                ("active", mix(color, palette.text, _HOVER_SHARE)),
            ]
        },
    }
