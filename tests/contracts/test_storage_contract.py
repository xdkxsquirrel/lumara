"""What every database must do. These tests use nothing but the `Storage` port."""

from __future__ import annotations

import traceback
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from fakes import START, FixedClock
from lumara.engine.ports.storage import Storage
from lumara.engine.records import RecordNotFoundError, StaleRecordError, StorageError, Stored
from storage_samples import DATABASES, Note, OpenWindow, Person

ONE_DAY = timedelta(days=1)
PRIVATE = "Jane Example"
PRIVATE_PHONE = "+1 801 555 0100"


@pytest.fixture(name="clock")
def clock_fixture() -> FixedClock:
    """Return the clock that every window uses."""
    return FixedClock()


@pytest.fixture(name="open_window", params=DATABASES.values(), ids=DATABASES.keys())
def open_window_fixture(
    request: pytest.FixtureRequest, tmp_path: Path, clock: FixedClock
) -> OpenWindow:
    """Create a new database, and return the function that opens it."""
    window: OpenWindow = request.param(tmp_path, clock)
    return window


@pytest.fixture(name="storage")
def storage_fixture(open_window: OpenWindow) -> Iterator[Storage]:
    """Yield the first window."""
    with open_window() as storage:
        yield storage


@pytest.fixture(name="other")
def other_fixture(open_window: OpenWindow) -> Iterator[Storage]:
    """Yield the window of someone else."""
    with open_window() as storage:
        yield storage


def add(storage: Storage, value: Person | Note) -> Stored[Person] | Stored[Note]:
    """Save a new record in a block of its own."""
    with storage.write() as work:
        return work.add(value)


def save(storage: Storage, record: Stored[Person], **changes: object) -> Stored[Person]:
    """Change some fields of a person in a block of its own."""
    with storage.write() as work:
        return work.save(replace(record, value=replace(record.value, **changes)))


def load(storage: Storage, record_id: UUID) -> Stored[Person]:
    """Load a person in a block of its own."""
    with storage.read() as view:
        return view.get(Person, record_id)


# --- Saving and loading --------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        Person("Zoë 🌵 O'Brien", "+1 801 555 0100", 12, datetime(2026, 7, 1, 1, 2, 3, 4, UTC)),
        Person("Only a name"),
        Person("", "", -1),
        Person("  two\nlines\t ", "'; DROP TABLE person; --", 9_007_199_254_740_993),
        Person("Other zone", last_visit=START.astimezone(timezone(timedelta(hours=-6)))),
    ],
    ids=["full", "empty-fields", "empty-text", "unusual-text", "other-zone"],
)
def test_record_is_loaded_as_it_was_added(value: Person, storage: Storage) -> None:
    """Empty text and a missing value stay different, and no character is lost."""
    added = add(storage, value)
    assert added == Stored(added.id, value, START, START, 1)
    assert isinstance(added.id, UUID)
    assert load(storage, added.id) == added


def test_equal_records_get_different_ids(storage: Storage) -> None:
    """Two customers can have the same name."""
    with storage.write() as work:
        assert work.add(Person("Same")).id != work.add(Person("Same")).id


def test_saved_change_is_loaded(storage: Storage, clock: FixedClock) -> None:
    """The version and the time of the change go up, and the rest stays."""
    first = add(storage, Person("Before", "123", 1, START))
    bystander = add(storage, Person("Someone else"))
    clock.move_forward(ONE_DAY)
    second = save(storage, first, name="After", phone=None, last_visit=None)
    changed = Person("After", None, 1, None)
    assert second == Stored(first.id, changed, START, START + ONE_DAY, 2)
    assert load(storage, first.id) == second
    assert load(storage, bystander.id) == bystander


def test_first_saved_time_cannot_be_changed(storage: Storage, clock: FixedClock) -> None:
    """A mistake in a service does not rewrite the history of a record."""
    first = add(storage, Person("Name"))
    clock.move_forward(ONE_DAY)
    second = save(storage, replace(first, created_at=clock.now()))
    assert second.created_at == START
    assert load(storage, first.id) == second


def test_block_sees_its_own_changes(storage: Storage) -> None:
    """A service can load a record again that it has just saved."""
    with storage.write() as work:
        added = work.add(Person("New"))
        assert work.get(Person, added.id) == added
        saved = work.save(added)
        assert work.get(Person, added.id) == saved


def test_records_stay_after_closing(open_window: OpenWindow) -> None:
    """Everything is still there at the next start."""
    with open_window() as storage:
        person = add(storage, Person("Name"))
        note = add(storage, Note(person.id, "Text"))
        person = save(storage, person, visits=5)
    with open_window() as storage, storage.read() as view:
        assert view.get(Person, person.id) == person
        assert view.get(Note, note.id) == note


# --- Two people ----------------------------------------------------------------------------


def test_second_person_cannot_overwrite_the_first(storage: Storage, other: Storage) -> None:
    """Both open the same version, and only the first one can save."""
    opened = add(storage, Person("Name", "123"))
    also_opened = load(other, opened.id)
    saved = save(storage, opened, phone="456")
    with pytest.raises(StaleRecordError) as raised:
        save(other, also_opened, name=PRIVATE)
    assert (raised.value.kind, raised.value.record_id) == (Person, opened.id)
    assert load(other, opened.id) == saved


def test_second_person_can_save_after_loading_again(storage: Storage, other: Storage) -> None:
    """Both changes are kept in the end."""
    opened = add(storage, Person("Name", "123"))
    save(storage, opened, phone="456")
    last = save(other, load(other, opened.id), name="Other")
    assert (last.row_version, last.value) == (3, Person("Other", "456"))
    assert load(storage, opened.id) == last


def test_old_version_is_refused_in_the_same_block(storage: Storage) -> None:
    """A service must go on with the record that `save` returns."""
    opened = add(storage, Person("Name"))
    with pytest.raises(StaleRecordError), storage.write() as work:
        work.save(opened)
        work.save(opened)
    assert load(storage, opened.id) == opened


def test_open_block_keeps_its_view(storage: Storage, other: Storage) -> None:
    """A report does not mix old and new values while someone saves."""
    opened = add(storage, Person("Name"))
    with storage.read() as view:
        assert view.get(Person, opened.id) == opened
        saved = save(other, opened, name="New")
        assert view.get(Person, opened.id) == opened
    assert load(storage, opened.id) == saved


def test_unfinished_change_is_not_visible(storage: Storage, other: Storage) -> None:
    """Others see a change only when the whole block is saved."""
    opened = add(storage, Person("Name"))
    with storage.write() as work:
        saved = work.save(opened)
        assert load(other, opened.id) == opened
    assert load(other, opened.id) == saved


# --- Errors --------------------------------------------------------------------------------


def test_missing_record_is_reported(storage: Storage) -> None:
    """Loading and saving name the record that does not exist."""
    missing = Stored(uuid4(), Person(PRIVATE), START, START, 1)
    for use in (lambda: load(storage, missing.id), lambda: save(storage, missing)):
        with pytest.raises(RecordNotFoundError) as raised:
            use()
        assert (raised.value.kind, raised.value.record_id) == (Person, missing.id)


def test_id_of_another_kind_is_not_found(storage: Storage) -> None:
    """A person is never returned as a note."""
    person = add(storage, Person("Name"))
    with pytest.raises(RecordNotFoundError), storage.read() as view:
        view.get(Note, person.id)


def test_error_undoes_the_whole_block(storage: Storage) -> None:
    """Neither the changed record nor the new one is saved, and the error stays the same."""
    opened = add(storage, Person("Name"))
    problem = ValueError("Stop")
    with pytest.raises(ValueError, match="Stop") as raised, storage.write() as work:
        work.save(replace(opened, value=Person("Changed")))
        added = work.add(Person("New"))
        raise problem
    assert raised.value is problem
    assert load(storage, opened.id) == opened
    with pytest.raises(RecordNotFoundError):
        load(storage, added.id)


def test_stale_record_undoes_the_whole_block(storage: Storage, other: Storage) -> None:
    """A note about a change must not stay when the change itself is refused."""
    opened = add(storage, Person("Name"))
    saved = save(other, opened, name="New")
    with pytest.raises(StaleRecordError), storage.write() as work:
        note = work.add(Note(opened.id, "Changed the name"))
        work.save(opened)
    assert load(storage, opened.id) == saved
    with pytest.raises(RecordNotFoundError), storage.read() as view:
        view.get(Note, note.id)


def test_link_to_a_missing_record_is_refused(storage: Storage) -> None:
    """The message and the original error contain nothing from the record."""
    with pytest.raises(StorageError) as raised:
        add(storage, Note(uuid4(), PRIVATE))
    assert PRIVATE not in "".join(traceback.format_exception(raised.value))


def test_stale_record_error_contains_no_value(storage: Storage) -> None:
    """Neither the saved values nor the refused ones are shown."""
    opened = add(storage, Person(PRIVATE, PRIVATE_PHONE))
    save(storage, opened, visits=1)
    with pytest.raises(StaleRecordError) as raised:
        save(storage, opened, visits=2)
    shown = "".join(traceback.format_exception(raised.value))
    assert PRIVATE not in shown
    assert PRIVATE_PHONE not in shown
