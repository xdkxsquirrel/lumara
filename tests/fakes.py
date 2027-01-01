"""Stand-ins for the outside world, which tests can control."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from lumara.engine.ports.clock import Clock
from lumara.engine.ports.settings import SettingsStore
from lumara.engine.settings import AppSettings, LoadedSettings, SettingsError, SettingsProblem

# Any time works. This one has no zeros in its last parts, so that a lost digit is noticed.
START = datetime(2026, 7, 1, 18, 30, 15, 123_456, UTC)


class FixedClock(Clock):
    """A clock that stands still until a test moves it."""

    def __init__(self, start: datetime = START) -> None:
        """Set the time.

        Args:
            start: The first time to show, in UTC.
        """
        self._now = start

    def now(self) -> datetime:
        """Return the chosen time."""
        return self._now

    def move_forward(self, step: timedelta) -> None:
        """Let some time pass."""
        self._now += step


class MemorySettings(SettingsStore):
    """Keeps the settings in memory. A test can change them, or let an access fail.

    Attributes:
        stored: The settings, which a test can change like another window does.
        problems: What `load` reports.
        load_error: The message of the error that `load` raises, or nothing.
        save_error: The message of the error that `save` raises, or nothing.
    """

    def __init__(self, stored: AppSettings) -> None:
        """Store the first settings."""
        self.stored = stored
        self.problems: tuple[SettingsProblem, ...] = ()
        self.load_error = ""
        self.save_error = ""

    def load(self) -> LoadedSettings:
        """Return the stored settings."""
        if self.load_error:
            raise SettingsError(self.load_error)
        return LoadedSettings(self.stored, self.problems)

    def save(self, settings: AppSettings) -> None:
        """Store other settings."""
        if self.save_error:
            raise SettingsError(self.save_error)
        self.stored = settings
