"""Turns a palette into the settings of every widget.

The `ttk` themes are based on `clam`, which takes its shapes but not its settings. Each color that
is missing here falls back to a beige that is built into Tk. `tests/test_theme.py` finds such a
color by comparing pictures of both themes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from lumara.ui.palettes import Palette

# The settings of each ttk style, in the form that `ttk.Style.theme_settings` takes.
StyleSettings = dict[str, Any]

# What classic widgets need to look like the others. A screen can still choose something else.
# The names are written as in the Tk option database.
CLASSIC_DEFAULTS: Mapping[str, str] = {
    # Tk would use a typewriter font and a raised frame.
    "Text.font": "TkTextFont",
    "Text.relief": "flat",
    "Text.borderWidth": "0",
    "Text.highlightThickness": "1",
    "Listbox.relief": "flat",
    "Listbox.borderWidth": "0",
    "Listbox.highlightThickness": "1",
    "Canvas.highlightThickness": "0",
    # Otherwise, each menu starts with a dashed line that turns it into a window.
    "Menu.tearOff": "0",
}

# How far a surface moves toward the text color. Clearly visible, but the text stays readable.
_HOVER_SHARE = 0.08
_PRESSED_SHARE = 0.18
# Visible as a line or a groove, without drawing attention away from the content.
_LINE_SHARE = 0.16
# Shows that something cannot be used, and can still be read.
_DISABLED_SHARE = 0.5
# Space above and below the text of a row in a list, in pixels at 100% scale.
_ROW_SPACE = 8


@dataclass(frozen=True)
class Sizes:
    """The sizes that depend on the screen and on the Windows text settings.

    Attributes:
        scale: The size of a pixel at 100% scale, for example 1.25.
        line_height: The height of a line in the normal font, in real pixels.
    """

    scale: float
    line_height: int

    def pixels(self, size: int) -> int:
        """Return the real size of something that has this size at 100% scale."""
        return max(1, round(size * self.scale))


def mix(color: str, other: str, share: float) -> str:
    """Return a color between two others.

    Args:
        color: The first color as `#rrggbb`.
        other: The second color as `#rrggbb`.
        share: How much of the second color to use, from 0 to 1.
    """
    pairs = ((int(color[i : i + 2], 16), int(other[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(a + (b - a) * share):02x}" for a, b in pairs)


def ttk_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return the settings of every ttk style in one theme."""
    styles: StyleSettings = {}
    builders: tuple[Callable[[Palette, Sizes], StyleSettings], ...] = (
        _basic_styles,
        _button_styles,
        _choice_styles,
        _field_styles,
        _list_styles,
        _tab_styles,
        _bar_styles,
    )
    for build in builders:
        styles.update(build(palette, sizes))
    return styles


def classic_options(palette: Palette) -> Mapping[str, Mapping[str, str]]:
    """Return the colors of the widgets that do not use ttk styles, by widget class.

    The names are written as in the Tk option database. In lower case, they are the names that
    `configure` takes.
    """
    selection = {"selectBackground": palette.accent, "selectForeground": palette.on_accent}
    edge = {"highlightBackground": palette.border, "highlightColor": palette.accent}
    content = {"background": palette.surface, "foreground": palette.text, **selection, **edge}
    disabled = mix(palette.text, palette.surface, _DISABLED_SHARE)
    return {
        "Toplevel": {"background": palette.canvas},
        "Canvas": {"background": palette.canvas, "insertBackground": palette.text}
        | selection
        | edge
        | {"highlightBackground": palette.canvas},
        "Listbox": {**content, "disabledForeground": disabled},
        "Text": {
            **content,
            "insertBackground": palette.text,
            # Tk keeps the text color of the selection, so another background would hide the text.
            "inactiveSelectBackground": palette.accent,
        },
        "Menu": {
            "background": palette.surface,
            "foreground": palette.text,
            "activeBackground": palette.accent,
            "activeForeground": palette.on_accent,
            "disabledForeground": disabled,
            "selectColor": palette.text,
        },
    }


def _flat(color: str) -> dict[str, str]:
    """Return one color for a widget and for the two lines that would make it look raised."""
    return {"background": color, "lightcolor": color, "darkcolor": color}


def _flat_map(**colors: str) -> dict[str, list[tuple[str, str]]]:
    """Return the colors of a flat widget by state. The first state that fits wins."""
    states = list(colors.items())
    return {name: states for name in ("background", "lightcolor", "darkcolor")}


def _basic_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return what all widgets share, and the simple ones."""
    line = mix(palette.canvas, palette.text, _LINE_SHARE)
    disabled = mix(palette.text, palette.canvas, _DISABLED_SHARE)
    return {
        ".": {
            "configure": {
                **_flat(palette.canvas),
                "foreground": palette.text,
                "font": "TkDefaultFont",
                "bordercolor": palette.border,
                "focuscolor": palette.accent,
                "troughcolor": line,
                "fieldbackground": palette.surface,
                "insertcolor": palette.text,
                "insertwidth": sizes.pixels(1),
                "selectbackground": palette.accent,
                "selectforeground": palette.on_accent,
                "arrowcolor": palette.text,
            },
            "map": {
                "foreground": [("disabled", disabled)],
                "arrowcolor": [("disabled", disabled)],
            },
        },
        "TSeparator": {"configure": {"background": line}},
        "TLabelframe": {
            "configure": {
                "bordercolor": line,
                "borderwidth": 1,
                "relief": "raised",
                "padding": sizes.pixels(8),
            }
        },
        "Sash": {"configure": {"sashthickness": sizes.pixels(6)}},
    }


def _button_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return normal buttons, main buttons, and buttons that open a menu."""
    return {
        "TButton": _button(palette, sizes, palette.surface, palette.text),
        "TMenubutton": _button(palette, sizes, palette.surface, palette.text),
        "Accent.TButton": _button(palette, sizes, palette.accent, palette.on_accent),
    }


def _button(palette: Palette, sizes: Sizes, color: str, text: str) -> dict[str, Any]:
    """Return the settings of one kind of button."""
    line = mix(palette.canvas, palette.text, _LINE_SHARE)
    # Toward the normal text color, and not the one on the button. This makes a main button
    # stronger in both themes, so its text gets easier to read.
    states = _flat_map(
        disabled=palette.canvas,
        pressed=mix(color, palette.text, _PRESSED_SHARE),
        active=mix(color, palette.text, _HOVER_SHARE),
    )
    return {
        "configure": {
            **_flat(color),
            "foreground": text,
            "focuscolor": text,
            # Without these two, clam draws no edge.
            "relief": "raised",
            "borderwidth": 1,
            "anchor": "center",
            "padding": (sizes.pixels(12), sizes.pixels(4)),
            "arrowsize": sizes.pixels(5),
            "arrowpadding": sizes.pixels(3),
        },
        "map": {**states, "bordercolor": [("disabled", line), ("focus", palette.accent)]},
    }


def _choice_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return check boxes and radio buttons."""
    disabled = mix(palette.surface, palette.text, _LINE_SHARE)
    style = {
        "configure": {
            "indicatorbackground": palette.surface,
            "indicatorforeground": palette.on_accent,
            "upperbordercolor": palette.border,
            "lowerbordercolor": palette.border,
            "indicatorsize": sizes.pixels(13),
            "indicatormargin": (sizes.pixels(1), sizes.pixels(1), sizes.pixels(6), sizes.pixels(1)),
            "padding": sizes.pixels(2),
        },
        "map": {
            "indicatorbackground": [
                ("disabled", disabled),
                ("selected", palette.accent),
                ("alternate", palette.accent),
                ("active", mix(palette.surface, palette.text, _HOVER_SHARE)),
            ],
        },
    }
    return {"TCheckbutton": style, "TRadiobutton": style}


def _field_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return the fields in which the user types or chooses."""
    edge = [("focus", palette.accent)]
    style = {
        "configure": {
            **_flat(palette.surface),
            "padding": sizes.pixels(4),
            "arrowsize": sizes.pixels(13),
        },
        "map": {
            "fieldbackground": [("disabled", palette.canvas), ("readonly", palette.surface)],
            "background": [
                ("disabled", palette.canvas),
                ("active", mix(palette.surface, palette.text, _HOVER_SHARE)),
            ],
            # Two lines in the accent color. One alone is easy to miss.
            "bordercolor": edge,
            "lightcolor": edge,
            "darkcolor": edge,
        },
    }
    return {"TEntry": style, "TCombobox": style, "TSpinbox": style}


def _list_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return lists with columns, and their headings."""
    heading = mix(palette.canvas, palette.text, _HOVER_SHARE)
    return {
        "Treeview": {
            "configure": {
                **_flat(palette.surface),
                "rowheight": sizes.line_height + sizes.pixels(_ROW_SPACE),
                "indicatorsize": sizes.pixels(12),
            },
            "map": {
                "background": [("selected", palette.accent)],
                "foreground": [("selected", palette.on_accent)],
            },
        },
        "Heading": {
            "configure": {
                **_flat(heading),
                "font": "TkHeadingFont",
                "padding": (sizes.pixels(6), sizes.pixels(4)),
            },
            "map": _flat_map(active=mix(palette.canvas, palette.text, _PRESSED_SHARE)),
        },
    }


def _tab_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return pages with tabs."""
    line = mix(palette.canvas, palette.text, _LINE_SHARE)
    return {
        "TNotebook": {
            "configure": {
                "bordercolor": line,
                "tabmargins": (sizes.pixels(2), sizes.pixels(4), sizes.pixels(2), 0),
            }
        },
        "TNotebook.Tab": {
            "configure": {
                **_flat(mix(palette.canvas, palette.text, _HOVER_SHARE)),
                "bordercolor": line,
                "foreground": palette.muted_text,
                "padding": (sizes.pixels(12), sizes.pixels(5)),
            },
            "map": {
                **_flat_map(
                    selected=palette.canvas,
                    active=mix(palette.canvas, palette.text, _LINE_SHARE),
                ),
                "foreground": [("selected", palette.text), ("active", palette.text)],
            },
        },
    }


def _bar_styles(palette: Palette, sizes: Sizes) -> StyleSettings:
    """Return scroll bars, sliders, and progress bars."""
    thumb = mix(palette.canvas, palette.text, 2 * _LINE_SHARE)
    bar = {
        "configure": {
            **_flat(thumb),
            "bordercolor": mix(palette.canvas, palette.text, _LINE_SHARE),
            "troughcolor": mix(palette.canvas, palette.text, _HOVER_SHARE),
            "arrowsize": sizes.pixels(13),
            # No pattern on the handle. Tk 8.6 uses the first name, and Tk 9 the second.
            "gripcount": 0,
            "gripsize": 0,
        },
        "map": _flat_map(
            disabled=mix(palette.canvas, palette.text, _HOVER_SHARE), active=palette.border
        ),
    }
    progress = {
        "configure": {
            **_flat(palette.accent),
            "bordercolor": mix(palette.canvas, palette.text, _LINE_SHARE),
            "thickness": sizes.pixels(12),
        }
    }
    return {"TScrollbar": bar, "TScale": bar, "TProgressbar": progress}
