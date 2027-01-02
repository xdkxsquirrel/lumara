"""Checks who may do what, and that the newest role counts."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from itertools import product
from pathlib import Path
from uuid import uuid4

import pytest

from fakes import FixedClock
from lumara.adapters.database.storage import SqlStorage
from lumara.engine.models.users import Role
from lumara.engine.permissions import (
    Permission,
    PermissionDeniedError,
    allows,
    load_user_with,
)
from lumara.engine.records import StorageError
from storage_samples import open_lumara
from user_samples import add_user, change_user

# A decision for every pair. A new role or permission fails the test until it is added here.
DECISIONS = {
    (Role.ADMINISTRATOR, Permission.MANAGE_USERS): True,
    (Role.STAFF, Permission.MANAGE_USERS): False,
}
MESSAGE = "You do not have the permission to do this. Ask an administrator."


@pytest.fixture(name="storage")
def storage_fixture(tmp_path: Path) -> Iterator[SqlStorage]:
    """Yield a new database with Lumara's own tables."""
    with open_lumara(tmp_path / "lumara.db", FixedClock()) as storage:
        yield storage


def test_every_role_has_a_decision_for_every_permission() -> None:
    """Nobody gets a permission because it was forgotten."""
    answers = {pair: allows(*pair) for pair in product(Role, Permission)}
    assert answers == DECISIONS


def test_allowed_person_is_returned_as_stored(storage: SqlStorage) -> None:
    """A service can then also use the name and the version."""
    jane = add_user(storage, "jane", role=Role.ADMINISTRATOR)
    with storage.read() as view:
        assert load_user_with(view, jane.id, Permission.MANAGE_USERS) == jane
    with storage.write() as work:
        assert load_user_with(work, jane.id, Permission.MANAGE_USERS) == jane


@pytest.mark.parametrize(
    "changes",
    [{"role": Role.STAFF}, {"is_active": False}, {"role": Role.STAFF, "is_active": False}],
)
def test_lost_permission_counts_at_once(
    changes: dict[str, object], storage: SqlStorage, caplog: pytest.LogCaptureFixture
) -> None:
    """The log names the person, and the message does not say why."""
    jane = add_user(storage, "jane", role=Role.ADMINISTRATOR)
    change_user(storage, jane.id, **changes)
    with pytest.raises(PermissionDeniedError) as raised, storage.read() as view:
        load_user_with(view, jane.id, Permission.MANAGE_USERS)
    assert str(raised.value) == MESSAGE
    line = ("WARNING", f"User {jane.id} was refused: Permission.MANAGE_USERS")
    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [line]


def test_unknown_person_is_refused(storage: SqlStorage) -> None:
    """The ID can come from another database. It is no error in the data of this one."""
    with pytest.raises(PermissionDeniedError) as raised, storage.read() as view:
        load_user_with(view, uuid4(), Permission.MANAGE_USERS)
    assert not isinstance(raised.value, StorageError)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


def test_problem_of_the_database_is_not_a_refusal(
    storage: SqlStorage, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An administrator would otherwise look for a mistake in the roles."""
    caplog.set_level(logging.DEBUG)

    class Broken:
        """A transaction on a disk that has failed."""

        def get(self, *_: object) -> None:
            """Fail like the database does."""
            raise StorageError("planted")

    with pytest.raises(StorageError, match="planted"):
        load_user_with(Broken(), uuid4(), Permission.MANAGE_USERS)
    assert caplog.records == []
