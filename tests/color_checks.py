"""Measures how well two colors can be told apart."""

from __future__ import annotations

# The lowest contrast that WCAG 2.1 level AA allows for text of a normal size.
MINIMUM_TEXT_CONTRAST = 4.5
# The lowest contrast that the same rules allow for edges and filled areas.
MINIMUM_SHAPE_CONTRAST = 3.0


def brightness(color: str) -> float:
    """Return the relative luminance of a `#rrggbb` color, as WCAG 2.1 defines it.

    All numbers come from that definition. They describe how bright a screen shows each
    value, and how strongly the eye reacts to red, green, and blue.
    """
    parts = [int(color[start : start + 2], 16) / 255 for start in (1, 3, 5)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    """Return the WCAG contrast of two colors, from 1 (the same) to 21 (black on white)."""
    darker, lighter = sorted((brightness(first), brightness(second)))
    return (lighter + 0.05) / (darker + 0.05)
