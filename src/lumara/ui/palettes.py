"""The colors of the light and the dark theme.

This module does not import Tkinter, so the colors can be checked without a window.
`tests/test_palettes.py` measures that every text stays readable on its background.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from lumara.engine.settings import Theme


@dataclass(frozen=True)
class Palette:
    """The colors of one theme, each as `#rrggbb` text.

    Attributes:
        canvas: The window background.
        surface: The background of lists, fields, and cards.
        text: Normal text.
        muted_text: Less important text.
        border: The edges of fields and buttons.
        accent: The background of main buttons and the selected row. Too faint for text.
        on_accent: Text on `accent`.
        link: Blue text.
        error: Messages about something that failed.
        warning: Messages about something to check.
        success: Messages about something that worked.
    """

    canvas: str
    surface: str
    text: str
    muted_text: str
    border: str
    accent: str
    on_accent: str
    link: str
    error: str
    warning: str
    success: str


# The canvas and the accent come from the original Lumara. Its blue, gray, and red were too faint
# for text on that canvas, so `link`, `muted_text`, and `error` are darker here.
_LIGHT = Palette(
    canvas="#f5f7fa",
    surface="#ffffff",
    text="#212529",
    muted_text="#565e64",
    border="#7d858d",
    accent="#0d6efd",
    on_accent="#ffffff",
    link="#0a58ca",
    error="#b02a37",
    warning="#664d03",
    success="#146c43",
)

# The same hues, but lighter, because dark colors disappear on a dark background.
_DARK = Palette(
    canvas="#212529",
    surface="#2b3035",
    text="#dee2e6",
    muted_text="#adb5bd",
    border="#8c959f",
    accent="#6ea8fe",
    on_accent="#212529",
    link="#8bb9fe",
    error="#ea868f",
    warning="#ffda6a",
    success="#75b798",
)

PALETTES: Mapping[Theme, Palette] = {Theme.LIGHT: _LIGHT, Theme.DARK: _DARK}
