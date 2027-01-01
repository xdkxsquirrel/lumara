"""The settings Lumara needs on one computer before its database opens, and their rules.

Settings for the whole office belong in the database. Passwords and tokens belong in Windows
Credential Manager and never appear here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

ChoiceT = TypeVar("ChoiceT", bound=Enum)


class SettingsError(Exception):
    """The stored settings exist but cannot be read, or new settings cannot be saved."""


class LogLevel(Enum):
    """The least serious kind of message that the log file keeps."""

    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class Theme(Enum):
    """The set of colors that the window uses."""

    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True)
class AppSettings:
    """Every setting for this computer. Each field has a default, so Lumara can always start."""

    # Shows what Lumara did without the detail that only a developer needs.
    log_level: LogLevel = LogLevel.INFO
    # Keeps the look of the original Lumara for people who already know it.
    theme: Theme = Theme.LIGHT


@dataclass(frozen=True)
class SettingsProblem:
    """Something in the stored settings that was not used.

    Attributes:
        field: The setting, or the name of the file when none of it can be used.
        message: An explanation for the user, without the value that was refused.
    """

    field: str
    message: str


@dataclass(frozen=True)
class LoadedSettings:
    """Settings that are safe to use, and what had to be replaced with a default."""

    settings: AppSettings
    problems: tuple[SettingsProblem, ...]


def parse_settings(values: Mapping[str, object]) -> LoadedSettings:
    """Check stored values, and use the default for each one that is missing or not allowed.

    Names that this version does not know are ignored, because a newer version may have
    written them.

    Args:
        values: The stored settings by name.

    Returns:
        The settings to use, with one problem for each value that is not allowed.
    """
    defaults = AppSettings()
    problems: list[SettingsProblem] = []
    settings = AppSettings(
        log_level=_read_choice(values, "log_level", defaults.log_level, problems),
        theme=_read_choice(values, "theme", defaults.theme, problems),
    )
    return LoadedSettings(settings, tuple(problems))


def settings_values(settings: AppSettings) -> dict[str, object]:
    """Return the settings by name, in the form that `parse_settings` reads."""
    return {"log_level": settings.log_level.value, "theme": settings.theme.value}


def _read_choice(
    values: Mapping[str, object], field: str, default: ChoiceT, problems: list[SettingsProblem]
) -> ChoiceT:
    """Return the stored choice, or add a problem and return the default.

    Args:
        values: The stored settings by name.
        field: The setting to read.
        default: The value to use when the stored one is missing or not allowed. Its class
            lists the allowed values.
        problems: The list that receives a problem.
    """
    if field not in values:
        return default
    choices = type(default)
    try:
        return choices(values[field])
    except ValueError:
        allowed = ", ".join(str(choice.value) for choice in choices)
        # The refused value is left out, because it could be private text pasted by mistake.
        message = f"The value is not allowed, so {default.value} is used. Allowed: {allowed}."
        problems.append(SettingsProblem(field, message))
        return default
