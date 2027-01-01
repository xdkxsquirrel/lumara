"""Where the settings for this computer are kept."""

from __future__ import annotations

from typing import Protocol

from lumara.engine.settings import AppSettings, LoadedSettings


class SettingsStore(Protocol):
    """Loads and saves `AppSettings`."""

    def load(self) -> LoadedSettings:
        """Return the stored settings, with defaults for what is missing or not allowed.

        Raises:
            SettingsError: If settings exist but cannot be read.
        """
        ...

    def save(self, settings: AppSettings) -> None:
        """Store the settings, and keep stored entries that this version does not know.

        Raises:
            SettingsError: If the settings cannot be saved. The stored ones are unchanged.
        """
        ...
