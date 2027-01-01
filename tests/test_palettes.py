"""Checks that the colors of each theme are complete and easy to read."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import asdict, fields

import pytest

from color_checks import MINIMUM_SHAPE_CONTRAST, MINIMUM_TEXT_CONTRAST, brightness, contrast
from lumara.engine.settings import Theme
from lumara.ui.palettes import PALETTES, Palette

BACKGROUNDS = ("canvas", "surface")
# What each color lies on, and the contrast it needs there.
# Every other field of Palette needs an entry here, or a test fails.
CONTRAST_RULES: dict[str, tuple[tuple[str, ...], float]] = {
    "text": (BACKGROUNDS, MINIMUM_TEXT_CONTRAST),
    "muted_text": (BACKGROUNDS, MINIMUM_TEXT_CONTRAST),
    "link": (BACKGROUNDS, MINIMUM_TEXT_CONTRAST),
    "error": (BACKGROUNDS, MINIMUM_TEXT_CONTRAST),
    "warning": (BACKGROUNDS, MINIMUM_TEXT_CONTRAST),
    "success": (BACKGROUNDS, MINIMUM_TEXT_CONTRAST),
    "on_accent": (("accent",), MINIMUM_TEXT_CONTRAST),
    "border": (BACKGROUNDS, MINIMUM_SHAPE_CONTRAST),
    "accent": (BACKGROUNDS, MINIMUM_SHAPE_CONTRAST),
}
COLOR_PAIRS = [
    pytest.param(theme, color, background, minimum, id=f"{theme.value}-{color}-on-{background}")
    for theme in Theme
    for color, (backgrounds, minimum) in CONTRAST_RULES.items()
    for background in backgrounds
]


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("#000000", "#ffffff", 21.0),
        ("#ffffff", "#000000", 21.0),
        ("#6ea8fe", "#6ea8fe", 1.0),
        # A well-known pair: the lightest gray that is still allowed as text on white.
        ("#767676", "#ffffff", 4.54),
        # One color at a time, so that a mix-up of red, green, and blue is noticed.
        ("#ff0000", "#ffffff", 4.00),
        ("#00ff00", "#ffffff", 1.37),
        ("#0000ff", "#ffffff", 8.59),
    ],
)
def test_contrast_calculation(first: str, second: str, expected: float) -> None:
    """The calculation agrees with published values, which have two decimal places."""
    assert contrast(first, second) == pytest.approx(expected, abs=0.005)


def test_every_theme_has_a_palette() -> None:
    """A new theme cannot be chosen before it has colors."""
    assert set(PALETTES) == set(Theme)


@pytest.mark.parametrize("theme", Theme)
def test_colors_have_one_format(theme: Theme) -> None:
    """Tkinter would also accept names such as `SystemWindow`, which Windows can change."""
    for name, color in asdict(PALETTES[theme]).items():
        assert re.fullmatch("#[0-9a-f]{6}", color), name


def test_every_color_has_a_contrast_rule() -> None:
    """A new color cannot be added without saying where it must be readable."""
    assert {*CONTRAST_RULES, *BACKGROUNDS} == {field.name for field in fields(Palette)}


@pytest.mark.parametrize(("theme", "color", "background", "minimum"), COLOR_PAIRS)
def test_color_is_readable(theme: Theme, color: str, background: str, minimum: float) -> None:
    """The exact contrast counts, because some colors are only just above the limit."""
    colors = asdict(PALETTES[theme])
    assert contrast(colors[color], colors[background]) >= minimum


def test_light_theme_keeps_the_original_colors() -> None:
    """People who know the old Lumara recognize the new one."""
    assert PALETTES[Theme.LIGHT].canvas == "#f5f7fa"
    assert PALETTES[Theme.LIGHT].accent == "#0d6efd"


def test_dark_theme_is_dark() -> None:
    """Its background is darker than its text, and the light theme is the other way around."""
    light, dark = PALETTES[Theme.LIGHT], PALETTES[Theme.DARK]
    for background in BACKGROUNDS:
        assert brightness(getattr(dark, background)) < brightness(dark.text)
        assert brightness(getattr(light, background)) > brightness(light.text)


def test_palettes_need_no_window() -> None:
    """The colors can be used where Tkinter is missing."""
    code = "import sys, lumara.ui.palettes; sys.exit('tkinter' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
