"""Reads the time from the computer."""

from __future__ import annotations

from datetime import UTC, datetime

from lumara.engine.ports.clock import Clock


class SystemClock(Clock):
    """The clock that Lumara uses outside of tests."""

    def now(self) -> datetime:
        """Return the computer's time in UTC."""
        return datetime.now(UTC)
