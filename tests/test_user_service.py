"""Checks that only administrators manage users, and that one of them is always left."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, fields, replace
from datetime import timedelta
from itertools import product
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from fakes import FixedClock
from lumara.adapters.database import connection as connection_module
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.runtime.log_format import SafeFormatter
from lumara.engine import users as users_module
from lumara.engine.input_errors import InputError
from lumara.engine.models.users import Role, User
from lumara.engine.permissions import PermissionDeniedError
from lumara.engine.records import RecordNotFoundError, StaleRecordError, Stored
from lumara.engine.sign_in import SignInError, SignInService
from lumara.engine.users import UserService, UserSummary
from storage_samples import open_lumara
from user_samples import PASSWORD, SlowHasher, add_user, change_user, load_users

TEMPORARY, OWN = "a temporary sentence", "a sentence of my own"
TAKEN = "Another user has this username. It can also belong to an account that is turned off."
# Long enough for another thread to finish, if nothing stops it. Here, it needs a few milliseconds.
BLOCKED_SECONDS = 0.3
# Without a limit, a mistake in the service would let a test wait forever instead of failing.
TOGETHER_SECONDS = 5

Action = Callable[[UserService, UUID, UserSummary], object]

# One call of each method. The second argument is who asks, and the third one who is changed.
CHANGES: dict[str, Action] = {
    "add_user": lambda service, actor, _: service.add_user(
        actor, "new", "New Example", Role.STAFF, TEMPORARY
    ),
    "change_user": lambda service, actor, user: service.change_user(
        actor, replace(user, full_name="Other Example")
    ),
    "set_active": lambda service, actor, user: service.set_active(actor, user, False),
    "reset_password": lambda service, actor, user: service.reset_password(actor, user, TEMPORARY),
}
ACTIONS: dict[str, Action] = {
    "list_users": lambda service, actor, _: service.list_users(actor),
    **CHANGES,
}


@pytest.fixture(name="clock")
def clock_fixture() -> FixedClock:
    """Return the clock of the database."""
    return FixedClock()


@pytest.fixture(name="storage")
def storage_fixture(tmp_path: Path, clock: FixedClock) -> Iterator[SqlStorage]:
    """Yield a new database with Lumara's own tables."""
    with open_lumara(tmp_path / "lumara.db", clock) as storage:
        yield storage


@pytest.fixture(name="other")
def other_fixture(tmp_path: Path, storage: SqlStorage) -> Iterator[SqlStorage]:
    """Yield the same database in the window of somebody else."""
    with open_lumara(tmp_path / "lumara.db", FixedClock()) as other:
        yield other


@dataclass(frozen=True)
class Office:
    """Everything that a test of the service needs.

    Attributes:
        storage: The database.
        hasher: Calculates quickly, and lets a test do something meanwhile.
        service: The service to check.
        sign_in: The service that checks passwords.
        jane: The ID of the only administrator.
        sam: The ID of somebody from the staff.
    """

    storage: SqlStorage
    hasher: SlowHasher
    service: UserService
    sign_in: SignInService
    jane: UUID
    sam: UUID

    def see(self, user_id: UUID) -> UserSummary:
        """Return a user as a window would have received it just now."""
        return see(self.storage, user_id)

    def users(self) -> dict[UUID, Stored[User]]:
        """Return all users by their ID. Those from the same moment have no certain order."""
        return {record.id: record for record in load_users(self.storage)}


@pytest.fixture(name="office")
def office_fixture(storage: SqlStorage) -> Office:
    """Return an office with two people."""
    hasher = SlowHasher()
    jane = add_user(storage, "jane", full_name="Jane Example", role=Role.ADMINISTRATOR)
    return Office(
        storage,
        hasher,
        UserService(storage, hasher),
        SignInService(storage, hasher, FixedClock()),
        jane.id,
        add_user(storage, "sam").id,
    )


def see(storage: SqlStorage, user_id: UUID) -> UserSummary:
    """Return a user as the window with this database would have received it just now."""
    with storage.read() as view:
        return users_module._summary(view.get(User, user_id))


# --- Who may do it -------------------------------------------------------------------------


def test_every_method_is_checked_here() -> None:
    """A new method fails this test until it has a line in the tables above."""
    methods = {name for name in vars(UserService) if not name.startswith("_")}
    assert methods == set(ACTIONS)


@pytest.mark.parametrize("name", ACTIONS)
def test_administrator_may_do_everything(name: str, office: Office) -> None:
    """Each change returns what the list shows afterwards."""
    result = ACTIONS[name](office.service, office.jane, office.see(office.sam))
    listed = office.service.list_users(office.jane)
    assert result == listed or result in listed


@pytest.mark.parametrize("actor", ["staff", "was-demoted", "was-turned-off", "unknown"])
@pytest.mark.parametrize("name", ACTIONS)
def test_nobody_else_may_do_anything(name: str, actor: str, office: Office) -> None:
    """Nothing is changed, also when the person was an administrator at the sign-in."""
    target = office.see(office.sam)
    if actor == "was-demoted":
        change_user(office.storage, office.jane, role=Role.STAFF)
    elif actor == "was-turned-off":
        change_user(office.storage, office.jane, is_active=False)
    actor_id = {"staff": office.sam, "unknown": uuid4()}.get(actor, office.jane)
    before = office.users()
    with pytest.raises(PermissionDeniedError):
        ACTIONS[name](office.service, actor_id, target)
    assert office.users() == before


@pytest.mark.parametrize("name", ["add_user", "reset_password"])
def test_permission_can_be_lost_during_the_calculation(
    name: str, office: Office, other: SqlStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database is free during this time, so a colleague can turn off the account."""
    monkeypatch.setattr(connection_module, "BUSY_WAIT_SECONDS", 0.1)
    target = see(other, office.sam)
    office.hasher.meanwhile = lambda: change_user(other, office.jane, is_active=False)
    with pytest.raises(PermissionDeniedError):
        ACTIONS[name](office.service, office.jane, target)
    assert see(other, office.jane).is_active is False
    assert see(other, office.sam) == target
    assert len(office.users()) == 2


@pytest.mark.parametrize("name", CHANGES)
def test_permission_cannot_be_lost_before_the_change_is_saved(
    name: str, office: Office, other: SqlStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody who takes away the role at this moment has to wait for the end of the change."""
    check = users_module.load_user_with
    colleague = threading.Thread(
        target=change_user, args=(other, office.jane), kwargs={"role": Role.STAFF}
    )
    waited: list[bool] = []

    def check_slowly(*arguments: object) -> Stored[User]:
        """Let the colleague try it after the check."""
        record = check(*arguments)
        colleague.start()
        colleague.join(BLOCKED_SECONDS)
        waited.append(colleague.is_alive())
        return record

    target = see(other, office.sam)
    monkeypatch.setattr(users_module, "load_user_with", check_slowly)
    CHANGES[name](office.service, office.jane, target)
    colleague.join(TOGETHER_SECONDS)
    assert waited == [True]
    assert see(other, office.jane).role is Role.STAFF


# --- One administrator is always left ------------------------------------------------------


def change_role(role: Role) -> Action:
    """Return an action that gives somebody a role."""
    return lambda service, actor, user: service.change_user(actor, replace(user, role=role))


def turn(active: bool) -> Action:
    """Return an action that turns an account on or off."""
    return lambda service, actor, user: service.set_active(actor, user, active)


STEPS = [change_role(Role.STAFF), change_role(Role.ADMINISTRATOR), turn(False), turn(True)]


def test_no_order_of_changes_removes_the_last_administrator(office: Office) -> None:
    """Try every step from every state that two administrators can reach, until nothing is new."""
    both = (office.jane, add_user(office.storage, "kim", role=Role.ADMINISTRATOR).id)
    start = ((Role.ADMINISTRATOR, True), (Role.ADMINISTRATOR, True))
    reached, waiting = {start}, [start]
    while waiting:
        state = waiting.pop()
        for actor, target, step in product(both, both, STEPS):
            for user_id, (role, is_active) in zip(both, state, strict=True):
                change_user(office.storage, user_id, role=role, is_active=is_active)
            try:
                step(office.service, actor, office.see(target))
            except (InputError, PermissionDeniedError):
                continue
            users = [office.see(user_id) for user_id in both]
            after = tuple((user.role, user.is_active) for user in users)
            if after not in reached:
                reached.add(after)
                waiting.append(after)
    assert all((Role.ADMINISTRATOR, True) in state for state in reached)
    # Each of the two can be in any of four states while the other one is an active administrator.
    assert len(reached) == 7


@pytest.mark.parametrize("step", [change_role(Role.STAFF), turn(False)], ids=["demote", "turn-off"])
def test_two_administrators_at_the_same_moment(
    step: Action, office: Office, other: SqlStorage
) -> None:
    """The first one wins. The second one is no administrator any more."""
    rounds = 10
    kim = add_user(other, "kim", role=Role.ADMINISTRATOR).id
    together = threading.Barrier(2, timeout=TOGETHER_SECONDS)
    outcomes: list[str] = []

    def act(window: UserService, actor: UUID, target: UserSummary) -> None:
        """Change the other administrator, and note what happened."""
        together.wait()
        try:
            step(window, actor, target)
            outcomes.append("done")
        except PermissionDeniedError:
            outcomes.append("refused")

    for _ in range(rounds):
        for user_id in (office.jane, kim):
            change_user(other, user_id, role=Role.ADMINISTRATOR, is_active=True)
        outcomes.clear()
        calls = [
            (office.service, office.jane, see(other, kim)),
            (UserService(other, office.hasher), kim, see(other, office.jane)),
        ]
        threads = [threading.Thread(target=act, args=call) for call in calls]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(outcomes) == ["done", "refused"]
        users = [see(other, user_id) for user_id in (office.jane, kim)]
        left = [user for user in users if user.is_active and user.role is Role.ADMINISTRATOR]
        assert len(left) == 1


def test_nobody_changes_their_own_role(office: Office) -> None:
    """Not even when there is another administrator. The other fields are no problem."""
    add_user(office.storage, "kim", role=Role.ADMINISTRATOR)
    before = office.see(office.jane)
    with pytest.raises(InputError) as raised:
        office.service.change_user(
            office.jane, replace(before, role=Role.STAFF, full_name="Other Example")
        )
    assert raised.value.field == "role"
    assert str(raised.value) == "You cannot change your own role. Ask another administrator."
    assert office.see(office.jane) == before
    office.service.change_user(
        office.jane, replace(before, username="jane.b", full_name="Jane B. Example")
    )
    after = office.see(office.jane)
    assert (after.username, after.full_name) == ("jane.b", "Jane B. Example")
    assert after.role is Role.ADMINISTRATOR


def test_nobody_turns_off_their_own_account(office: Office) -> None:
    """Not even when there is another administrator."""
    add_user(office.storage, "kim", role=Role.ADMINISTRATOR)
    before = office.see(office.jane)
    with pytest.raises(InputError) as raised:
        office.service.set_active(office.jane, before, False)
    assert raised.value.field == "is_active"
    assert str(raised.value) == "You cannot turn off your own account. Ask another administrator."
    assert office.see(office.jane) == before


# --- The changes ---------------------------------------------------------------------------


def test_new_user_must_choose_a_password(office: Office) -> None:
    """The administrator knows the first one."""
    added = office.service.add_user(office.jane, " Zoë ", " Zoë  Example ", Role.STAFF, TEMPORARY)
    assert added == UserSummary(added.id, 1, "zoë", "Zoë Example", Role.STAFF, True, True)
    assert office.see(added.id) == added
    user = office.sign_in.sign_in("zoë", TEMPORARY)
    assert (user.id, user.must_change_password) == (added.id, True)
    office.sign_in.change_own_password(user.id, TEMPORARY, OWN)
    assert office.see(added.id) == replace(added, row_version=2, must_change_password=False)


@pytest.mark.parametrize("who", ["staff", "own"])
def test_user_with_a_reset_password_must_choose_another(who: str, office: Office) -> None:
    """Only the temporary one works. An administrator can also do this for the own account."""
    before = office.see(office.sam if who == "staff" else office.jane)
    after = office.service.reset_password(office.jane, before, TEMPORARY)
    assert after == replace(before, row_version=2, must_change_password=True)
    with pytest.raises(SignInError):
        office.sign_in.sign_in(before.username, PASSWORD)
    assert office.sign_in.sign_in(before.username, TEMPORARY).must_change_password is True


def test_changed_user_keeps_everything_else(office: Office) -> None:
    """The account and the password have methods of their own."""
    before = office.see(office.sam)
    wanted = replace(
        before,
        username=" SAM.E ",
        full_name=" Sam  E. Example ",
        role=Role.ADMINISTRATOR,
        is_active=False,
        must_change_password=True,
    )
    after = office.service.change_user(office.jane, wanted)
    assert after == UserSummary(
        office.sam, 2, "sam.e", "Sam E. Example", Role.ADMINISTRATOR, True, False
    )
    assert office.see(office.sam) == after
    assert office.sign_in.sign_in("sam.e", PASSWORD).role is Role.ADMINISTRATOR


def test_account_can_be_turned_off_and_on(office: Office) -> None:
    """The password stays the same, for somebody who comes back."""
    before = office.see(office.sam)
    off = office.service.set_active(office.jane, before, False)
    assert off == replace(before, row_version=2, is_active=False)
    with pytest.raises(SignInError, match="turned off"):
        office.sign_in.sign_in("sam", PASSWORD)
    on = office.service.set_active(office.jane, off, True)
    assert on == replace(before, row_version=3)
    assert office.sign_in.sign_in("sam", PASSWORD).id == office.sam


def test_users_are_sorted_by_name(office: Office, clock: FixedClock) -> None:
    """Capital letters and accents do not matter. Turned off accounts are at the end."""
    names = ["Zoe", "élodie", "adam", "Emil", "Bob", "Élodie"]
    for number, name in enumerate(names):
        clock.move_forward(timedelta(seconds=1))
        # The second person with the same name was added later, and has the earlier username.
        add_user(office.storage, f"user{9 - number}", full_name=name)
    add_user(office.storage, "off", full_name="Aaron", is_active=False)
    add_user(office.storage, "gone", full_name="Zoe", is_active=False)
    listed = [(user.full_name, user.username) for user in office.service.list_users(office.jane)]
    assert listed == [
        ("adam", "user7"),
        ("Bob", "user5"),
        ("Élodie", "user4"),
        ("élodie", "user8"),
        ("Emil", "user6"),
        ("Jane Example", "jane"),
        ("Sam Example", "sam"),
        ("Zoe", "user9"),
        ("Aaron", "off"),
        ("Zoe", "gone"),
    ]


# --- What is refused -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"username": "two words"}, "username"),
        ({"full_name": " "}, "full_name"),
        ({"password": "short"}, "password"),
        ({"username": "Newcomer", "password": "I am NEWCOMER today"}, "password"),
    ],
)
def test_bad_field_of_a_new_user(changes: dict[str, str], field: str, office: Office) -> None:
    """The window shows the message beside this field."""
    before = office.users()
    values = {"username": "new", "full_name": "New Example", "password": TEMPORARY, **changes}
    with pytest.raises(InputError) as raised:
        office.service.add_user(office.jane, role=Role.STAFF, **values)
    assert raised.value.field == field
    assert office.users() == before


@pytest.mark.parametrize("changes", [{"username": "two words"}, {"full_name": " "}])
def test_bad_field_of_a_changed_user(changes: dict[str, str], office: Office) -> None:
    """The user stays as it was."""
    before = office.see(office.sam)
    with pytest.raises(InputError) as raised:
        office.service.change_user(office.jane, replace(before, **changes))
    assert [raised.value.field] == list(changes)
    assert office.see(office.sam) == before


@pytest.mark.parametrize("password", ["short", "I am SAMUEL today"])
def test_bad_temporary_password(password: str, office: Office) -> None:
    """The rules are the same as for an own password."""
    before = office.see(add_user(office.storage, "samuel").id)
    with pytest.raises(InputError) as raised:
        office.service.reset_password(office.jane, before, password)
    assert raised.value.field == "password"
    assert office.see(before.id) == before


@pytest.mark.parametrize("is_active", [True, False])
@pytest.mark.parametrize("username", ["sam", " SAM "])
def test_taken_username(username: str, is_active: bool, office: Office) -> None:
    """The message also explains a name that is not among the active users."""
    kim = office.see(add_user(office.storage, "kim").id)
    change_user(office.storage, office.sam, is_active=is_active)
    before = office.users()
    tries: list[Callable[[], object]] = [
        lambda: office.service.add_user(
            office.jane, username, "New Example", Role.STAFF, TEMPORARY
        ),
        lambda: office.service.change_user(office.jane, replace(kim, username=username)),
    ]
    for try_it in tries:
        with pytest.raises(InputError) as raised:
            try_it()
        assert (raised.value.field, str(raised.value)) == ("username", TAKEN)
    assert office.users() == before


@pytest.mark.parametrize("name", ["change_user", "set_active", "reset_password"])
def test_change_by_somebody_else_is_kept(name: str, office: Office) -> None:
    """The window has an older version. The real one may look very different by now."""
    opened = office.see(office.sam)
    change_user(office.storage, office.sam, full_name="Changed Elsewhere")
    before = office.users()
    with pytest.raises(StaleRecordError) as raised:
        CHANGES[name](office.service, office.jane, opened)
    assert (raised.value.kind, raised.value.record_id) == (User, office.sam)
    assert office.users() == before


@pytest.mark.parametrize("name", ["change_user", "set_active", "reset_password"])
def test_user_who_does_not_exist(name: str, office: Office) -> None:
    """This is no question of permissions."""
    with pytest.raises(RecordNotFoundError):
        CHANGES[name](office.service, office.jane, replace(office.see(office.sam), id=uuid4()))


# --- Secrets, and the log ------------------------------------------------------------------


def test_summary_has_everything_except_the_hash() -> None:
    """A field that is added to users later needs a decision here."""
    kept = {field.name for field in fields(UserSummary)} - {"id", "row_version"}
    assert {field.name for field in fields(User)} - kept == {"password_hash"}


def test_log_names_users_only_by_their_id(office: Office, caplog: pytest.LogCaptureFixture) -> None:
    """Somebody can find out later who has changed what."""
    caplog.set_level(logging.DEBUG)
    new = office.service.add_user(office.jane, "new", "New Example", Role.STAFF, TEMPORARY)
    office.service.change_user(office.jane, replace(new, role=Role.ADMINISTRATOR))
    off = office.service.set_active(office.jane, office.see(office.sam), False)
    on = office.service.set_active(office.jane, off, True)
    office.service.reset_password(office.jane, on, TEMPORARY)
    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
        ("INFO", f"User {office.jane} added user {new.id}: Role.STAFF"),
        ("INFO", f"User {office.jane} changed user {new.id}: Role.ADMINISTRATOR"),
        ("INFO", f"User {office.jane} turned off user {office.sam}"),
        ("INFO", f"User {office.jane} turned on user {office.sam}"),
        ("INFO", f"User {office.jane} reset the password of user {office.sam}"),
    ]
    # The real log shows the IDs and the roles too, and does not replace them.
    line = SafeFormatter().format(caplog.records[1])
    assert line.endswith(f"lumara.engine.users {caplog.records[1].getMessage()}")


def test_refused_change_is_not_logged_as_done(
    office: Office, caplog: pytest.LogCaptureFixture
) -> None:
    """The log must be right about who has changed what."""
    caplog.set_level(logging.DEBUG)
    with pytest.raises(InputError):
        office.service.set_active(office.jane, office.see(office.jane), False)
    with pytest.raises(InputError):
        office.service.add_user(office.jane, "jane", "Jane Example", Role.STAFF, TEMPORARY)
    assert caplog.records == []
