"""Checks what only the SQL storage has. The contract tests cover everything else."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID

import pytest

from fakes import START, FixedClock
from lumara.adapters.database.connection import Database
from lumara.adapters.database.storage import SqlStorage
from lumara.engine.ports.storage import WriteTransaction
from lumara.engine.records import StaleRecordError, StorageError, Stored
from storage_samples import RECORD_TABLES, Person, create_sqlite


@dataclass(frozen=True)
class Unknown:
    """A record that was never connected to a table."""

    text: str


@pytest.fixture(name="storage")
def storage_fixture(tmp_path: Path) -> Iterator[SqlStorage]:
    """Yield a storage with empty tables for the made-up records."""
    create_sqlite(tmp_path, FixedClock())
    with closing(SqlStorage(Database(tmp_path / "lumara.db"), RECORD_TABLES, FixedClock())) as new:
        yield new


@pytest.mark.parametrize(
    "use",
    [
        lambda work: work.get(Unknown, UUID(int=1)),
        lambda work: work.find(Unknown, text="Jane Example"),
        lambda work: work.add(Unknown("Jane Example")),
        lambda work: work.save(Stored(UUID(int=1), Unknown("Jane Example"), START, START, 1)),
    ],
    ids=["get", "find", "add", "save"],
)
def test_record_without_a_table_is_a_mistake(
    use: Callable[[WriteTransaction], object], storage: SqlStorage
) -> None:
    """It is found in the first test that uses the record, and never reported as bad data."""
    with pytest.raises(TypeError) as raised, storage.write() as work:
        use(work)
    assert str(raised.value) == "Unknown has no table"


def test_only_one_of_several_simultaneous_saves_succeeds(storage: SqlStorage) -> None:
    """All threads have the same version, and save it at the same moment."""
    rounds, people = 20, 4
    with storage.write() as work:
        record = work.add(Person("Name"))
    barrier = threading.Barrier(people)
    outcomes: list[str] = []

    def save(opened: Stored[Person], name: str) -> None:
        """Save one change, and note whether it was accepted."""
        barrier.wait()
        try:
            with storage.write() as work:
                work.save(replace(opened, value=Person(name)))
            outcomes.append(name)
        except StaleRecordError:
            outcomes.append("stale")

    for number in range(rounds):
        outcomes.clear()
        names = [f"{number}-{person}" for person in range(people)]
        threads = [threading.Thread(target=save, args=(record, name)) for name in names]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        accepted = [outcome for outcome in outcomes if outcome != "stale"]
        assert (len(outcomes), len(accepted)) == (people, 1)
        with storage.read() as view:
            record = view.get(Person, record.id)
        # The accepted change is the one that stays.
        assert (record.value.name, record.row_version) == (accepted[0], number + 2)


def test_change_based_on_the_newest_record_always_succeeds(storage: SqlStorage) -> None:
    """A block that loads and then saves waits for its turn before it loads."""
    count, people = 20, 4
    with storage.write() as work:
        person_id = work.add(Person("Name")).id
    barrier = threading.Barrier(people)
    problems: list[Exception] = []

    def visit() -> None:
        """Count some visits, each one on top of the newest number."""
        barrier.wait()
        try:
            for _ in range(count):
                with storage.write() as work:
                    newest = work.get(Person, person_id)
                    more = replace(newest.value, visits=newest.value.visits + 1)
                    work.save(replace(newest, value=more))
        except StorageError as error:
            problems.append(error)

    threads = [threading.Thread(target=visit) for _ in range(people)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    with storage.read() as view:
        assert view.get(Person, person_id).value.visits == count * people


def test_nothing_is_opened_before_the_first_use(tmp_path: Path) -> None:
    """The screen can prepare its storage before the database is ready."""
    with closing(SqlStorage(Database(tmp_path / "new.db"), RECORD_TABLES, FixedClock())):
        assert list(tmp_path.iterdir()) == []


def test_close_releases_the_file(storage: SqlStorage, tmp_path: Path) -> None:
    """Windows can move the database afterwards."""
    with storage.write() as work:
        work.add(Person("Name"))
    storage.close()
    assert [file.name for file in tmp_path.iterdir()] == ["lumara.db"]
    (tmp_path / "lumara.db").rename(tmp_path / "moved.db")
