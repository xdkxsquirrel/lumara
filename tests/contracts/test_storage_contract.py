"""What every database must do. These tests use nothing but the `Storage` port."""

from __future__ import annotations

import threading
import traceback
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from fakes import START, FixedClock
from lumara.engine.ports.storage import Storage
from lumara.engine.records import RecordNotFoundError, StaleRecordError, StorageError, Stored
from storage_samples import DATABASES, Group, Note, OpenWindow, Person

ONE_DAY = timedelta(days=1)
PRIVATE = "Jane Example"
PRIVATE_PHONE = "+1 801 555 0100"
# Long enough for another thread to finish, if nothing stops it. Here, it needs a few milliseconds.
BLOCKED_SECONDS = 0.3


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
        Person("Choices", group=Group.PARTNER, is_active=False),
    ],
    ids=["full", "empty-fields", "empty-text", "unusual-text", "other-zone", "choices"],
)
def test_record_is_loaded_as_it_was_added(value: Person, storage: Storage) -> None:
    """Empty text and a missing value stay different, and no character is lost."""
    added = add(storage, value)
    assert added == Stored(added.id, value, START, START, 1)
    assert isinstance(added.id, UUID)
    loaded = load(storage, added.id)
    assert loaded == added
    # 1 and True are equal, so the comparison above does not notice a number.
    assert type(loaded.value.is_active) is bool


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


# --- Finding records -----------------------------------------------------------------------


@pytest.fixture(name="people")
def people_fixture(storage: Storage, clock: FixedClock) -> dict[str, Stored[Person]]:
    """Save some people on different days, and return them by name."""
    people = [
        Person("Zoë", "123", 1, START),
        Person("Adam", None, 2, None, Group.PARTNER),
        Person("Mia", "123", 2, None, Group.PARTNER, is_active=False),
        Person("zoë", "", 0),
    ]
    saved = {}
    for person in people:
        saved[person.name] = add(storage, person)
        clock.move_forward(ONE_DAY)
    add(storage, Note(saved["Adam"].id, "Zoë"))
    return saved


@pytest.mark.parametrize(
    ("values", "names"),
    [
        ({"name": "Zoë"}, ["Zoë"]),
        ({"phone": "123"}, ["Zoë", "Mia"]),
        ({"visits": 2}, ["Adam", "Mia"]),
        ({"last_visit": START.astimezone(timezone(timedelta(hours=-6)))}, ["Zoë"]),
        ({"group": Group.PARTNER}, ["Adam", "Mia"]),
        ({"is_active": True}, ["Zoë", "Adam", "zoë"]),
        ({"is_active": False}, ["Mia"]),
        ({"group": Group.PARTNER, "is_active": True}, ["Adam"]),
        ({"phone": "123", "visits": 2, "group": Group.PARTNER}, ["Mia"]),
        ({"phone": None}, ["Adam"]),
        ({"phone": ""}, ["zoë"]),
        ({"phone": None, "name": "Zoë"}, []),
        ({"name": "Zo"}, []),
        ({"name": "Zo%"}, []),
        ({"name": "' OR 1=1 --"}, []),
        ({}, ["Zoë", "Adam", "Mia", "zoë"]),
    ],
    ids=str,
)
def test_find_returns_exactly_the_matching_records(
    values: dict[str, object], names: list[str], storage: Storage, people: dict[str, Stored[Person]]
) -> None:
    """The oldest one is first, and everything about a record is there."""
    with storage.read() as view:
        found = view.find(Person, **values)
    assert found == [people[name] for name in names]


def test_find_uses_the_kind_of_record(storage: Storage, people: dict[str, Stored[Person]]) -> None:
    """A link to another record can be searched for."""
    with storage.read() as view:
        notes = view.find(Note, person_id=people["Adam"].id)
        assert [note.value.body for note in notes] == ["Zoë"]
        assert view.find(Note, person_id=people["Mia"].id) == []


def test_found_records_from_the_same_moment_have_a_fixed_order(storage: Storage) -> None:
    """A list does not change its order when it is opened again."""
    with storage.write() as work:
        # With ten records, the order of saving is the order of the IDs in 1 of 3.6 million cases.
        added = [work.add(Person(f"Person {number}")) for number in range(10)]
    with storage.read() as view:
        assert view.find(Person) == sorted(added, key=lambda person: str(person.id))


def test_changed_record_keeps_its_place(
    storage: Storage, people: dict[str, Stored[Person]]
) -> None:
    """The order is that of the first save, and only the new value is found."""
    changed = save(storage, people["Zoë"], phone="456")
    with storage.read() as view:
        assert view.find(Person)[0] == changed
        assert view.find(Person, phone="456") == [changed]
        assert view.find(Person, phone="123") == [people["Mia"]]


def test_block_finds_its_own_changes(storage: Storage, other: Storage) -> None:
    """A service can check whether a name is taken before it saves another one."""
    with storage.write() as work:
        assert work.find(Person, name="New") == []
        added = work.add(Person("New"))
        assert work.find(Person, name="New") == [added]
        with other.read() as view:
            assert view.find(Person, name="New") == []


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"nmae": PRIVATE}, "Person has no field nmae"),
        ({"id": uuid4()}, "Person has no field id"),
        ({"created_at": START}, "Person has no field created_at"),
        ({"name": "Name", "nmae": PRIVATE}, "Person has no field nmae"),
        ({"name": 424_242}, "Person.name cannot be of type int"),
        ({"name": None}, "Person.name cannot be of type NoneType"),
        ({"visits": "424242"}, "Person.visits cannot be of type str"),
        ({"last_visit": "2026-07-01"}, "Person.last_visit cannot be of type str"),
        ({"group": "customer"}, "Person.group cannot be of type str"),
        ({"is_active": 1}, "Person.is_active cannot be of type int"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_search_that_can_never_match_is_a_mistake(
    values: dict[str, object], message: str, storage: Storage
) -> None:
    """An empty list would look as if there were no such record."""
    with pytest.raises(TypeError) as raised, storage.read() as view:
        view.find(Person, **values)
    # The message is complete, so it does not repeat the value.
    assert str(raised.value) == message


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
        assert view.find(Person, name="Name") == [opened]
        assert view.find(Person, name="New") == []
    assert load(storage, opened.id) == saved


def test_unfinished_change_is_not_visible(storage: Storage, other: Storage) -> None:
    """Others see a change only when the whole block is saved."""
    opened = add(storage, Person("Name"))
    with storage.write() as work:
        saved = work.save(opened)
        assert load(other, opened.id) == opened
    assert load(other, opened.id) == saved


def test_rule_about_another_record_cannot_be_broken(storage: Storage, other: Storage) -> None:
    """Two people may turn each other off, but only while the other one is still on.

    Each block changes only one record, so their versions do not show that both belong together.
    """
    jane, sam = add(storage, Person("Jane")), add(storage, Person("Sam"))

    def turn_off_sam() -> None:
        """Do it in the other window, if Jane is on. A database may also refuse the whole block."""
        with suppress(StorageError), other.write() as work:
            if work.get(Person, jane.id).value.is_active:
                work.save(replace(sam, value=replace(sam.value, is_active=False)))

    colleague = threading.Thread(target=turn_off_sam)
    with suppress(StorageError), storage.write() as work:
        assert work.get(Person, sam.id).value.is_active
        colleague.start()
        colleague.join(BLOCKED_SECONDS)
        work.save(replace(jane, value=replace(jane.value, is_active=False)))
    colleague.join()
    with storage.read() as view:
        assert len(view.find(Person, is_active=True)) == 1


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
