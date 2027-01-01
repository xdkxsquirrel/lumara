"""Checks the rules for stored settings, without any file."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields

import pytest

from lumara.engine.settings import (
    AppSettings,
    LoadedSettings,
    LogLevel,
    Theme,
    parse_settings,
    settings_values,
)


@dataclass(frozen=True)
class FieldSample:
    """Values for testing one setting.

    Attributes:
        stored: An allowed stored value that is not the default.
        value: What `stored` becomes in `AppSettings`.
        refused: Stored values that are not allowed.
        allowed: Text that a problem must show, so the user can correct the value.
    """

    stored: object
    value: object
    refused: tuple[object, ...]
    allowed: str


# Every field of AppSettings needs an entry here, or a test fails.
FIELD_SAMPLES: Mapping[str, FieldSample] = {
    "log_level": FieldSample(
        stored="warning",
        value=LogLevel.WARNING,
        refused=("Jane Customer", "INFO", " info", "", None, 1, True, ["info"], {"info": 1}),
        allowed="debug, info, warning, error",
    ),
    "theme": FieldSample(
        stored="dark",
        value=Theme.DARK,
        refused=("Jane Customer", "DARK", " dark", "", None, 1, True, ["dark"], {"dark": 1}),
        allowed="light, dark",
    ),
}
FIELD_NAMES = [field.name for field in fields(AppSettings)]
REFUSED_VALUES = [
    pytest.param(name, value, id=f"{name}-{value!r}")
    for name, sample in FIELD_SAMPLES.items()
    for value in sample.refused
]


def stored_samples() -> dict[str, object]:
    """Return one allowed value for every setting, none of them the default."""
    return {name: sample.stored for name, sample in FIELD_SAMPLES.items()}


def test_every_setting_has_a_sample() -> None:
    """A new setting cannot be added without test values."""
    assert sorted(FIELD_SAMPLES) == sorted(FIELD_NAMES)


def test_no_stored_settings_gives_the_defaults() -> None:
    """An empty file is a normal start and not a problem."""
    assert parse_settings({}) == LoadedSettings(AppSettings(), ())
    assert AppSettings().log_level is LogLevel.INFO
    assert AppSettings().theme is Theme.LIGHT


@pytest.mark.parametrize("name", FIELD_NAMES)
def test_each_setting_is_read_and_written(name: str) -> None:
    """A stored value reaches its field and returns to the same stored value."""
    sample = FIELD_SAMPLES[name]
    loaded = parse_settings({name: sample.stored})
    assert loaded.problems == ()
    assert getattr(loaded.settings, name) == sample.value
    assert getattr(AppSettings(), name) != sample.value, "the sample must differ from the default"
    assert settings_values(loaded.settings)[name] == sample.stored


@pytest.mark.parametrize("level", LogLevel)
def test_every_log_level_survives_a_round_trip(level: LogLevel) -> None:
    """Each level can be stored and read again."""
    settings = AppSettings(log_level=level)
    assert parse_settings(settings_values(settings)) == LoadedSettings(settings, ())


@pytest.mark.parametrize("theme", Theme)
def test_every_theme_survives_a_round_trip(theme: Theme) -> None:
    """Each theme can be stored and read again."""
    settings = AppSettings(theme=theme)
    assert parse_settings(settings_values(settings)) == LoadedSettings(settings, ())


def test_settings_of_an_older_version_give_the_light_theme() -> None:
    """A file without a theme is not a mistake, and its other settings still count."""
    loaded = parse_settings({"log_level": "debug"})
    assert loaded == LoadedSettings(AppSettings(LogLevel.DEBUG, Theme.LIGHT), ())


@pytest.mark.parametrize(("name", "value"), REFUSED_VALUES)
def test_refused_value_uses_the_default_and_keeps_the_others(name: str, value: object) -> None:
    """One mistake changes one setting, and is reported with the allowed values."""
    loaded = parse_settings({**stored_samples(), name: value})
    assert getattr(loaded.settings, name) == getattr(AppSettings(), name)
    for other in set(FIELD_NAMES) - {name}:
        assert getattr(loaded.settings, other) == FIELD_SAMPLES[other].value
    assert [problem.field for problem in loaded.problems] == [name]
    assert FIELD_SAMPLES[name].allowed in loaded.problems[0].message


@pytest.mark.parametrize("name", FIELD_NAMES)
def test_problem_does_not_repeat_the_refused_value(name: str) -> None:
    """Text pasted into the wrong place does not spread to a message."""
    loaded = parse_settings({name: "Jane Customer"})
    assert "Jane" not in repr(loaded.problems)


def test_unknown_entries_are_ignored() -> None:
    """An entry from a newer version is not a mistake."""
    loaded = parse_settings({"from_a_newer_version": 1, **stored_samples()})
    assert loaded == parse_settings(stored_samples())
    assert loaded.problems == ()
