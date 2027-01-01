"""Stand-ins for the outside world, which tests can control."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from lumara.engine.ports.clock import Clock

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
