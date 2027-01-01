"""Changes the settings for this computer while Lumara runs."""

from __future__ import annotations

from dataclasses import replace

from lumara.engine.ports.settings import SettingsStore
from lumara.engine.settings import AppSettings, LoadedSettings, Theme


class SettingsEditor:
    """Changes one setting at a time, and keeps what something else has changed in between.

    Args:
        store: Where the settings are kept.
        settings: The settings that Lumara has started with.
    """

    def __init__(self, store: SettingsStore, settings: AppSettings) -> None:
        self._store = store
        self._settings = settings

    @property
    def settings(self) -> AppSettings:
        """The settings as they were last loaded or saved."""
        return self._settings

    def change_theme(self, theme: Theme) -> LoadedSettings:
        """Save another theme, and change no other setting.

        Args:
            theme: The theme that the user has chosen.

        Returns:
            The new settings. A problem means that another stored setting could not be used and
            now has its default. The user should hear about it.

        Raises:
            SettingsError: If the settings cannot be read or saved. `settings` stays as it was.
        """
        # Another window, or a person with a text editor, may have changed the stored ones.
        loaded = self._store.load()
        settings = replace(loaded.settings, theme=theme)
        self._store.save(settings)
        self._settings = settings
        # A stored theme that was not allowed does not matter any more.
        problems = tuple(problem for problem in loaded.problems if problem.field != "theme")
        return LoadedSettings(settings, problems)
