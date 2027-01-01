"""Checks that a change of one setting leaves everything else alone."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fakes import MemorySettings
from lumara.adapters.runtime.settings_file import JsonSettingsStore
from lumara.engine.settings import (
    AppSettings,
    LoadedSettings,
    LogLevel,
    SettingsError,
    SettingsProblem,
    Theme,
)
from lumara.engine.settings_editor import SettingsEditor

LIGHT = AppSettings(LogLevel.INFO, Theme.LIGHT)


@pytest.fixture
def store() -> MemorySettings:
    """Return a store with the light theme."""
    return MemorySettings(LIGHT)


@pytest.fixture
def editor(store: MemorySettings) -> SettingsEditor:
    """Return an editor that has started with the stored settings."""
    return SettingsEditor(store, LIGHT)


def test_theme_is_saved(store: MemorySettings, editor: SettingsEditor) -> None:
    """The editor, the store, and the answer agree, also after a second change."""
    assert editor.settings == LIGHT
    for theme in (Theme.DARK, Theme.LIGHT, Theme.LIGHT):
        expected = AppSettings(LogLevel.INFO, theme)
        assert editor.change_theme(theme) == LoadedSettings(expected, ())
        assert editor.settings == store.stored == expected


def test_change_of_another_window_is_kept(store: MemorySettings, editor: SettingsEditor) -> None:
    """The editor knows only what was stored when Lumara has started."""
    store.stored = AppSettings(LogLevel.DEBUG, Theme.LIGHT)
    editor.change_theme(Theme.DARK)
    assert editor.settings == store.stored == AppSettings(LogLevel.DEBUG, Theme.DARK)


@pytest.mark.parametrize("failure", ["load_error", "save_error"])
def test_failure_changes_nothing(
    failure: str, store: MemorySettings, editor: SettingsEditor
) -> None:
    """The caller gets the plain message, and the next try can work."""
    setattr(store, failure, "The file is in use")
    with pytest.raises(SettingsError, match="The file is in use"):
        editor.change_theme(Theme.DARK)
    assert editor.settings == store.stored == LIGHT
    setattr(store, failure, "")
    editor.change_theme(Theme.DARK)
    assert editor.settings.theme is Theme.DARK


def test_problems_are_returned(store: MemorySettings, editor: SettingsEditor) -> None:
    """The user must hear about a default. The theme is not one, because they have chosen it."""
    level = SettingsProblem("log_level", "The value is not allowed")
    store.problems = (SettingsProblem("theme", "The value is not allowed"), level)
    assert editor.change_theme(Theme.DARK).problems == (level,)


def test_real_file(tmp_path: Path) -> None:
    """Entries of a newer version stay, and a damaged file is set aside and reported."""
    path = tmp_path / "settings.json"
    editor = SettingsEditor(JsonSettingsStore(path), LIGHT)
    path.write_text('{"log_level": "debug", "newer": [1, 2]}', encoding="utf-8")
    assert editor.change_theme(Theme.DARK).problems == ()
    expected = {"log_level": "debug", "newer": [1, 2], "theme": "dark"}
    assert json.loads(path.read_bytes()) == expected
    path.write_text('{"log_level": "debug"', encoding="utf-8")
    loaded = editor.change_theme(Theme.DARK)
    assert loaded.settings == AppSettings(LogLevel.INFO, Theme.DARK)
    assert [problem.field for problem in loaded.problems] == ["settings.json"]
    assert json.loads(path.read_bytes()) == {"log_level": "info", "theme": "dark"}
    assert (tmp_path / "settings.damaged.json").read_text("utf-8") == '{"log_level": "debug"'
