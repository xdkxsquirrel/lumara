"""Keeps the settings for this computer in `settings.json`.

People may edit this file, so a mistake in it must not stop Lumara or lose what they wrote.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

from lumara.engine.ports.settings import SettingsStore
from lumara.engine.settings import (
    AppSettings,
    LoadedSettings,
    SettingsError,
    SettingsProblem,
    parse_settings,
    settings_values,
)

# More damaged files than this means that something keeps breaking the settings. A person
# should look at it, and Lumara should not fill the folder with copies.
MAX_DAMAGED_FILES = 20


class JsonSettingsStore(SettingsStore):
    """Loads and saves settings in one JSON file."""

    def __init__(self, path: Path) -> None:
        """Remember the file without opening it.

        Args:
            path: The settings file. Its folder must exist before the first save.
        """
        self._path = path

    def load(self) -> LoadedSettings:
        """Return the settings in the file, or the defaults when there is no file.

        A file that holds no usable settings is renamed and reported, never deleted.

        Raises:
            SettingsError: If the file cannot be opened, or is damaged and cannot be renamed.
        """
        content = self._read_content()
        if content is None:
            return LoadedSettings(AppSettings(), ())
        entries = _parse_entries(content)
        if entries is None:
            kept = self._set_damaged_file_aside()
            message = f"The file is damaged, so the default settings are used. It is now {kept}."
            return LoadedSettings(AppSettings(), (SettingsProblem(self._path.name, message),))
        return parse_settings(entries)

    def save(self, settings: AppSettings) -> None:
        """Write the settings, and keep entries in the file that this version does not know.

        Raises:
            SettingsError: If the file cannot be read or replaced. It is then unchanged.
        """
        content = self._read_content()
        entries = {} if content is None else _parse_entries(content)
        # The file was fine at startup, so someone is editing it. Saving would erase their work.
        if entries is None:
            raise SettingsError(
                f"Lumara did not save the settings, because {self._path} is damaged. "
                "Correct the file, or restart Lumara to start again with default settings."
            )
        # Plain ASCII output can hold any text that was read, even half of a character pair.
        text = json.dumps({**entries, **settings_values(settings)}, indent=2)
        try:
            self._replace_content(f"{text}\n".encode("ascii"))
        except OSError as error:
            raise self._access_error("save", error) from error

    def _read_content(self) -> bytes | None:
        """Return the file's content, or None when there is no file."""
        try:
            return self._path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            # The file may be fine, so using defaults could later replace good settings.
            raise self._access_error("read", error) from error

    def _set_damaged_file_aside(self) -> Path:
        """Rename the file to the first free name, and return that name."""
        for number in range(1, MAX_DAMAGED_FILES + 1):
            ending = "damaged" if number == 1 else f"damaged-{number}"
            target = self._path.with_name(f"{self._path.stem}.{ending}{self._path.suffix}")
            try:
                # On Windows, rename() refuses to replace an existing file.
                self._path.rename(target)
            except FileExistsError:
                continue
            except OSError as error:
                raise self._access_error("rename", error) from error
            return target
        raise SettingsError(
            f"The settings file {self._path} is damaged, and its folder already holds "
            f"{MAX_DAMAGED_FILES} damaged copies. Move the copies to another folder."
        )

    def _replace_content(self, content: bytes) -> None:
        """Replace the whole file in one step, so a crash leaves the old or the new settings."""
        temporary = self._path.with_name(f"{self._path.name}.{uuid4()}.tmp")
        try:
            with temporary.open("xb") as file:
                file.write(content)
                file.flush()
                # Without this, a power cut after the replacement could leave an empty file.
                os.fsync(file.fileno())
            os.replace(temporary, self._path)
        finally:
            # Nothing is left to delete after a successful replacement.
            temporary.unlink(missing_ok=True)

    def _access_error(self, action: str, error: OSError) -> SettingsError:
        """Describe a file problem in words that help the user to solve it."""
        reason = error.strerror or type(error).__name__
        return SettingsError(
            f"Lumara cannot {action} the settings file {self._path}. Windows reported: {reason}. "
            "Close other programs that use the file, and try again."
        )


def _parse_entries(content: bytes) -> dict[str, object] | None:
    """Return the entries of a JSON object, or None when the content is anything else."""
    try:
        # Notepad can add a marker to the start of the file, and utf-8-sig removes it.
        entries = json.loads(content.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        # ValueError covers wrong text encoding too. Very deep nesting gives RecursionError.
        return None
    return entries if isinstance(entries, dict) else None
