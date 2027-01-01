"""Checks that `settings.json` survives mistakes, crashes, and other programs."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from lumara.adapters.runtime import settings_file
from lumara.adapters.runtime.settings_file import MAX_DAMAGED_FILES, JsonSettingsStore
from lumara.engine.settings import AppSettings, LoadedSettings, LogLevel, SettingsError, Theme

DEFAULTS = LoadedSettings(AppSettings(), ())
QUIET = AppSettings(log_level=LogLevel.ERROR, theme=Theme.DARK)
DAMAGED_CONTENT = {
    "empty": b"",
    "cut-off": b'{"log_level": "debug"',
    "zero-bytes": b"\0" * 20,
    "utf-16": '{"log_level": "debug"}'.encode("utf-16"),
    "list": b"[]",
    "text": b'"debug"',
    "null": b"null",
    # Far more levels than Python allows, which raises a different error than other mistakes.
    "deeply-nested": b"[" * 200_000,
}


@pytest.fixture(name="path")
def path_fixture(tmp_path: Path) -> Path:
    """Return the settings path in an empty folder. The file does not exist yet."""
    return tmp_path / "settings.json"


@contextmanager
def reading_refused(path: Path) -> Iterator[None]:
    """Make Windows refuse to open the file, and allow it again afterwards."""
    user = os.environ["USERNAME"]
    # RD is the right to read the content.
    subprocess.run(["icacls", str(path), "/deny", f"{user}:(RD)"], check=True, capture_output=True)
    try:
        yield
    finally:
        subprocess.run(["icacls", str(path), "/remove:d", user], check=True, capture_output=True)


def folder_content(folder: Path) -> dict[str, bytes]:
    """Return every file in the folder by name."""
    return {file.name: file.read_bytes() for file in folder.iterdir()}


# --- Loading -----------------------------------------------------------------------------


def test_missing_file_gives_defaults_and_creates_nothing(path: Path) -> None:
    """The first start is not a problem, and loading never writes settings."""
    assert JsonSettingsStore(path).load() == DEFAULTS
    assert list(path.parent.iterdir()) == []


@pytest.mark.parametrize("marker", [b"", b"\xef\xbb\xbf"], ids=["plain", "notepad-marker"])
def test_good_file_is_read(path: Path, marker: bytes) -> None:
    """A file saved by Notepad with a marker at the start is not damaged."""
    path.write_bytes(marker + b'{"log_level": "error", "theme": "dark"}')
    assert JsonSettingsStore(path).load() == LoadedSettings(QUIET, ())


def test_refused_value_leaves_the_file_alone(path: Path) -> None:
    """A typing mistake is reported, and the user can still correct it."""
    path.write_bytes(b'{"log_level": "lots"}')
    loaded = JsonSettingsStore(path).load()
    assert loaded.settings == AppSettings()
    assert [problem.field for problem in loaded.problems] == ["log_level"]
    assert folder_content(path.parent) == {"settings.json": b'{"log_level": "lots"}'}


@pytest.mark.parametrize("content", DAMAGED_CONTENT.values(), ids=DAMAGED_CONTENT.keys())
def test_damaged_file_is_kept_and_reported(path: Path, content: bytes) -> None:
    """Lumara starts with defaults and says where the old file is."""
    path.write_bytes(content)
    loaded = JsonSettingsStore(path).load()
    kept = path.with_name("settings.damaged.json")
    assert loaded.settings == AppSettings()
    assert [problem.field for problem in loaded.problems] == ["settings.json"]
    assert str(kept) in loaded.problems[0].message
    assert folder_content(path.parent) == {kept.name: content}


def test_second_damaged_file_does_not_replace_the_first(path: Path) -> None:
    """Each damaged file gets its own name, and the message names the right one."""
    store = JsonSettingsStore(path)
    for content in (b"first", b"second"):
        path.write_bytes(content)
        loaded = store.load()
    assert "settings.damaged-2.json" in loaded.problems[0].message
    assert folder_content(path.parent) == {
        "settings.damaged.json": b"first",
        "settings.damaged-2.json": b"second",
    }


def test_too_many_damaged_files_stop_lumara(path: Path) -> None:
    """The last allowed name is used, and the next damaged file stays where it is."""
    store = JsonSettingsStore(path)
    for _ in range(MAX_DAMAGED_FILES):
        path.write_bytes(b"damaged")
        store.load()
    path.write_bytes(b"one more")
    before = folder_content(path.parent)
    assert len(before) == MAX_DAMAGED_FILES + 1
    with pytest.raises(SettingsError, match="Move the copies"):
        store.load()
    assert folder_content(path.parent) == before


def test_damaged_file_in_use_stops_lumara(path: Path) -> None:
    """Without a safe copy, defaults could later replace what the user wrote."""
    path.write_bytes(b"damaged")
    with path.open("rb"), pytest.raises(SettingsError, match="cannot rename"):
        JsonSettingsStore(path).load()
    assert folder_content(path.parent) == {"settings.json": b"damaged"}


# --- Saving ------------------------------------------------------------------------------


def test_save_and_load(path: Path) -> None:
    """Saved settings return, in a file that a person can read and edit."""
    store = JsonSettingsStore(path)
    store.save(QUIET)
    assert store.load() == LoadedSettings(QUIET, ())
    expected = b'{\n  "log_level": "error",\n  "theme": "dark"\n}\n'
    assert folder_content(path.parent) == {"settings.json": expected}


def test_save_keeps_entries_of_a_newer_version(path: Path) -> None:
    """An older Lumara changes only the settings it knows."""
    newer = {
        "first": {"deep": [1, None, 2.5]},
        "log_level": "debug",
        "theme": "light",
        "name": "Müller",
        "x": "\ud800",
    }
    path.write_text(json.dumps(newer), encoding="utf-8")
    JsonSettingsStore(path).save(QUIET)
    saved = json.loads(path.read_bytes())
    assert saved == {**newer, "log_level": "error", "theme": "dark"}
    assert list(saved) == list(newer), "the order that the user chose should stay"


def test_save_while_the_file_is_open_changes_nothing(path: Path) -> None:
    """Windows refuses the replacement, and the old settings stay without leftovers."""
    path.write_bytes(b'{"log_level": "debug"}')
    with path.open("rb"), pytest.raises(SettingsError, match="Close other programs") as raised:
        JsonSettingsStore(path).save(QUIET)
    assert str(path) in str(raised.value)
    assert folder_content(path.parent) == {"settings.json": b'{"log_level": "debug"}'}


def test_save_without_a_folder_is_an_error(tmp_path: Path) -> None:
    """A failure to create the temporary file is reported the same way."""
    with pytest.raises(SettingsError, match="cannot save"):
        JsonSettingsStore(tmp_path / "missing" / "settings.json").save(QUIET)


def test_save_does_not_replace_a_damaged_file(path: Path) -> None:
    """Someone may be in the middle of editing the file."""
    path.write_bytes(b'{"log_level": ')
    with pytest.raises(SettingsError, match="is damaged"):
        JsonSettingsStore(path).save(QUIET)
    assert folder_content(path.parent) == {"settings.json": b'{"log_level": '}


def test_save_reaches_the_disk_before_the_replacement(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The order matters only in a power cut, so the test records the calls."""
    calls: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace

    def fsync(descriptor: int) -> None:
        """Record the call and flush the file."""
        calls.append("fsync")
        real_fsync(descriptor)

    def replace(source: Path, target: Path) -> None:
        """Record the call and replace the file."""
        calls.append("replace")
        real_replace(source, target)

    monkeypatch.setattr(settings_file.os, "fsync", fsync)
    monkeypatch.setattr(settings_file.os, "replace", replace)
    JsonSettingsStore(path).save(QUIET)
    assert calls == ["fsync", "replace"]


# --- A file that cannot be opened --------------------------------------------------------


def test_unreadable_file_is_not_treated_as_missing(path: Path) -> None:
    """Loading and saving both stop, because the file may hold good settings."""
    path.write_bytes(b'{"log_level": "debug"}')
    store = JsonSettingsStore(path)
    with reading_refused(path):
        with pytest.raises(SettingsError, match="cannot read"):
            store.load()
        with pytest.raises(SettingsError, match="cannot read"):
            store.save(QUIET)
    assert folder_content(path.parent) == {"settings.json": b'{"log_level": "debug"}'}
