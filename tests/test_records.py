"""Checks what a stored record guarantees, and that the storage port is hard to misuse."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest

from fakes import START, FixedClock
from lumara.adapters.runtime.system_clock import SystemClock
from lumara.engine.records import (
    RecordNotFoundError,
    StaleRecordError,
    StorageError,
    Stored,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RECORD_ID = UUID("0f8fad5b-d9cb-469f-a165-70867728950e")
PRIVATE = "Jane Example"
# Mypy finishes in seconds. This leaves room for a busy CI machine with an empty cache.
TOOL_TIMEOUT_SECONDS = 120


def stored(
    row_version: int = 1, created_at: datetime = START, updated_at: datetime = START
) -> Stored[str]:
    """Return a stored record that holds private text."""
    return Stored(RECORD_ID, PRIVATE, created_at, updated_at, row_version)


# --- Stored records ------------------------------------------------------------------------


def test_stored_record_is_changed_by_copying() -> None:
    """The original stays as it was, so a screen can still show it."""
    record = stored()
    changed = replace(record, value="New")
    assert (record.value, changed.value) == (PRIVATE, "New")
    assert (changed.id, changed.row_version) == (record.id, record.row_version)
    with pytest.raises(FrozenInstanceError):
        record.value = "New"


@pytest.mark.parametrize("version", [0, -1])
def test_version_below_one_is_refused(version: int) -> None:
    """Version 1 is the first one that storage gives."""
    with pytest.raises(ValueError, match="starts at 1") as raised:
        stored(row_version=version)
    assert PRIVATE not in str(raised.value)


@pytest.mark.parametrize("field", ["created_at", "updated_at"])
@pytest.mark.parametrize(
    "time",
    [START.replace(tzinfo=None), START.astimezone(timezone(timedelta(hours=-6)))],
    ids=["no-time-zone", "other-offset"],
)
def test_time_outside_utc_is_refused(field: str, time: datetime) -> None:
    """Otherwise the same event could have two different times."""
    with pytest.raises(ValueError, match="must be in UTC") as raised:
        stored(**{field: time})
    assert PRIVATE not in str(raised.value)


# --- Errors --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error_type", "message"),
    [(RecordNotFoundError, "cannot find this record"), (StaleRecordError, "Someone else changed")],
)
def test_record_errors(
    error_type: type[RecordNotFoundError | StaleRecordError], message: str
) -> None:
    """The user reads a plain sentence, and the log can name the record."""
    error = error_type(Stored, RECORD_ID)
    assert isinstance(error, StorageError)
    assert message in str(error)
    assert str(RECORD_ID) not in str(error)
    assert (error.kind, error.record_id) == (Stored, RECORD_ID)


# --- Clocks --------------------------------------------------------------------------------


def test_system_clock_gives_the_current_time_in_utc() -> None:
    """The result can be used for a stored record."""
    before = datetime.now(UTC)
    now = SystemClock().now()
    assert before <= now <= datetime.now(UTC)
    assert now.tzinfo is UTC
    assert stored(created_at=now).created_at == now


def test_fixed_clock_moves_only_when_told() -> None:
    """A test decides how much time passes."""
    clock = FixedClock()
    assert clock.now() == clock.now() == START
    clock.move_forward(timedelta(days=1))
    assert clock.now() == START + timedelta(days=1)


# --- The storage port ----------------------------------------------------------------------

# Every line with a comment is a mistake that Mypy must report with that error code.
PORT_USE = """
from uuid import UUID

from lumara.engine.ports.storage import Storage
from lumara.engine.records import Stored


class Person:
    name: str = ""


class Company:
    pass


def correct(storage: Storage, person: Stored[Person]) -> str:
    with storage.write() as work:
        added: Stored[Person] = work.add(Person())
        saved: Stored[Person] = work.save(work.get(Person, added.id))
        again: list[Stored[Person]] = work.find(Person, name="", age=None)
    with storage.read() as view:
        return view.get(Person, saved.id).value.name + view.find(Person)[0].value.name


def wrong(storage: Storage, person: Stored[Person]) -> None:
    with storage.read() as view:
        view.save(person)  # attr-defined
        view.add(Person())  # attr-defined
        company: Stored[Company] = view.get(Person, person.id)  # arg-type
        companies: list[Stored[Company]] = view.find(Person)  # arg-type
        view.find(Person, "name")  # call-arg
"""


def test_type_checker_finds_wrong_use_of_the_port(tmp_path: Path) -> None:
    """A save inside a read, or a mixed-up kind of record, is found before Lumara runs."""
    source = tmp_path / "port_use.py"
    source.write_text(PORT_USE, encoding="utf-8")
    options = ["--config-file", "pyproject.toml", "--cache-dir", str(tmp_path / "cache")]
    result = subprocess.run(
        [sys.executable, "-m", "mypy", *options, str(source)],
        cwd=REPO_ROOT,
        capture_output=True,
        encoding="utf-8",
        timeout=TOOL_TIMEOUT_SECONDS,
        check=False,
    )
    found = re.findall(r"port_use\.py:(\d+): error: .*\[([\w-]+)\]", result.stdout)
    lines = enumerate(PORT_USE.splitlines(), start=1)
    expected = [(str(number), line.split("# ")[1]) for number, line in lines if "  # " in line]
    assert found == expected, result.stdout + result.stderr
