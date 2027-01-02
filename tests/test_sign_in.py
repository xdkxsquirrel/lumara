"""Checks who gets into Lumara, and that nobody learns more than they should."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import FrozenInstanceError, fields, replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from fakes import FixedClock
from lumara.adapters.database import connection as connection_module
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.runtime.log_format import SafeFormatter
from lumara.engine.input_errors import InputError
from lumara.engine.models.users import Role, User
from lumara.engine.passwords import PasswordHasher
from lumara.engine.records import RecordNotFoundError, StaleRecordError, StorageError, Stored
from lumara.engine.sign_in import (
    AlreadySetUpError,
    SignedInUser,
    SignInError,
    SignInPausedError,
    SignInService,
)
from storage_samples import open_lumara

# The lowest numbers that scrypt allows, so that the tests are fast.
LOW_COST, NEXT_COST = 2, 4
PASSWORD, WRONG, NEW = "correct horse battery", "wrong horse battery", "another good sentence"
SAME_MESSAGE = "The username or the password is not right."
TURNED_OFF = "This account is turned off. Ask an administrator."
JUST_BEFORE = timedelta(seconds=30) - timedelta(microseconds=1)
# Threads that wait for each other need milliseconds. Without a limit, a mistake in the service
# would let the test wait forever instead of failing.
TOGETHER_SECONDS = 5


class SlowHasher(PasswordHasher):
    """Does something else during each calculation, as another window could.

    Attributes:
        calls: How many passwords were checked.
        meanwhile: What happens during each calculation.
    """

    def __init__(self, cost: int = LOW_COST) -> None:
        super().__init__(cost)
        self.calls = 0
        self.meanwhile: Callable[[], object] = lambda: None

    def hash(self, password: str) -> str:
        """Calculate a new hash."""
        self.meanwhile()
        return super().hash(password)

    def verify(self, password: str, stored: str) -> bool:
        """Check a password."""
        self.calls += 1
        self.meanwhile()
        return super().verify(password, stored)


@pytest.fixture(name="clock")
def clock_fixture() -> FixedClock:
    """Return the clock that measures the pause."""
    return FixedClock()


@pytest.fixture(name="storage")
def storage_fixture(tmp_path: Path, clock: FixedClock) -> Iterator[SqlStorage]:
    """Yield a new database with Lumara's own tables."""
    with open_lumara(tmp_path / "lumara.db", clock) as storage:
        yield storage


@pytest.fixture(name="hasher")
def hasher_fixture() -> SlowHasher:
    """Return a fast hasher that a test can watch."""
    return SlowHasher()


@pytest.fixture(name="service")
def service_fixture(storage: SqlStorage, hasher: SlowHasher, clock: FixedClock) -> SignInService:
    """Return the service before anybody has set up Lumara."""
    return SignInService(storage, hasher, clock)


@pytest.fixture(name="jane")
def jane_fixture(service: SignInService) -> SignedInUser:
    """Set up Lumara, and return the first administrator."""
    return service.create_first_administrator("Jane", "Jane Example", PASSWORD)


def add_user(storage: SqlStorage, username: str, **changes: object) -> Stored[User]:
    """Save another user with the usual password."""
    password_hash = PasswordHasher(LOW_COST).hash(PASSWORD)
    user = User(username, "Sam Example", Role.STAFF, password_hash, False, True)
    with storage.write() as work:
        return work.add(replace(user, **changes))


def change_user(storage: SqlStorage, user_id: object, **changes: object) -> None:
    """Change a user like an administrator in another window does."""
    with storage.write() as work:
        (record,) = [user for user in work.find(User) if user.id == user_id]
        work.save(replace(record, value=replace(record.value, **changes)))


def load_users(storage: SqlStorage) -> list[Stored[User]]:
    """Return all users."""
    with storage.read() as view:
        return view.find(User)


def fail(try_it: Callable[[], object], count: int = 1, message: str = SAME_MESSAGE) -> None:
    """Try something with a wrong password, and check what the user reads."""
    for _ in range(count):
        with pytest.raises(SignInError) as raised:
            try_it()
        assert type(raised.value) is SignInError
        assert str(raised.value) == message


# --- The first administrator ---------------------------------------------------------------


def test_first_administrator_can_sign_in(storage: SqlStorage, service: SignInService) -> None:
    """Nobody else exists before, and the person does not need another password."""
    assert service.needs_setup() is True
    jane = service.create_first_administrator(" Jane ", " Jane  Example ", PASSWORD)
    assert service.needs_setup() is False
    (record,) = load_users(storage)
    assert jane == SignedInUser(record.id, "jane", "Jane Example", Role.ADMINISTRATOR, False)
    assert record.value.is_active is True
    assert service.sign_in("JANE", PASSWORD) == jane


@pytest.mark.parametrize(
    ("username", "full_name", "password", "field"),
    [
        ("jane example", "Jane Example", PASSWORD, "username"),
        ("jane", " ", PASSWORD, "full_name"),
        ("jane", "Jane Example", "short", "password"),
        ("Jane", "Jane Example", "I am JANE and happy", "password"),
    ],
)
def test_setup_refuses_bad_fields(
    username: str, full_name: str, password: str, field: str, service: SignInService
) -> None:
    """The window can show the message beside the field, and nobody is created."""
    with pytest.raises(InputError) as raised:
        service.create_first_administrator(username, full_name, password)
    assert raised.value.field == field
    assert service.needs_setup() is True


@pytest.mark.parametrize("active", [True, False])
def test_setup_works_only_once(active: bool, storage: SqlStorage, service: SignInService) -> None:
    """Somebody could otherwise become an administrator without any password."""
    sam = add_user(storage, "sam", is_active=active)
    assert service.needs_setup() is False
    with pytest.raises(AlreadySetUpError, match="already set up in another window"):
        service.create_first_administrator("jane", "Jane Example", PASSWORD)
    assert load_users(storage) == [sam]


def test_two_windows_cannot_both_set_up_lumara(tmp_path: Path, clock: FixedClock) -> None:
    """Both calculate at the same moment, and only the first one can save."""
    people, path, results = 4, tmp_path / "lumara.db", []
    everybody = threading.Barrier(people, timeout=TOGETHER_SECONDS)

    def set_up(number: int) -> None:
        """Try to become the administrator in a window of its own."""
        hasher = SlowHasher()
        hasher.meanwhile = everybody.wait
        with open_lumara(path, clock) as storage:
            service = SignInService(storage, hasher, clock)
            try:
                service.create_first_administrator(f"user{number}", "Somebody", PASSWORD)
                results.append("created")
            except AlreadySetUpError:
                results.append("refused")

    with open_lumara(path, clock) as storage:
        windows = [threading.Thread(target=set_up, args=(number,)) for number in range(people)]
        for window in windows:
            window.start()
        for window in windows:
            window.join()
        assert sorted(results) == ["created", *["refused"] * (people - 1)]
        assert len(load_users(storage)) == 1


# --- Signing in ----------------------------------------------------------------------------


def test_wrong_username_and_wrong_password_look_the_same(
    jane: SignedInUser, service: SignInService, hasher: SlowHasher
) -> None:
    """Nobody can find out who has an account, not even from the time it takes."""
    for username in ("jane", "nobody", "jane example", "", PASSWORD):
        hasher.calls = 0
        fail(lambda name=username: service.sign_in(name, WRONG))
        assert hasher.calls == 1


@pytest.mark.parametrize("password", ["", " ", PASSWORD.upper(), f"{PASSWORD} "])
def test_password_must_match_exactly(
    password: str, jane: SignedInUser, service: SignInService
) -> None:
    """An empty field is no way in."""
    fail(lambda: service.sign_in("jane", password))


def test_password_of_another_user_is_wrong(storage: SqlStorage, service: SignInService) -> None:
    """Each password belongs to one username."""
    add_user(storage, "sam")
    add_user(storage, "jane", password_hash=PasswordHasher(LOW_COST).hash(NEW))
    fail(lambda: service.sign_in("sam", NEW))
    assert service.sign_in("sam", PASSWORD).username == "sam"


def test_turned_off_account_is_refused(storage: SqlStorage, service: SignInService) -> None:
    """Only the right password tells that the account exists."""
    add_user(storage, "sam", is_active=False)
    fail(lambda: service.sign_in("sam", PASSWORD), message=TURNED_OFF)
    fail(lambda: service.sign_in("sam", WRONG))


def test_sign_in_returns_what_windows_need(storage: SqlStorage, service: SignInService) -> None:
    """The hash stays behind, and a temporary password is pointed out."""
    sam = add_user(storage, "sam", must_change_password=True)
    user = service.sign_in("sam", PASSWORD)
    assert user == SignedInUser(sam.id, "sam", "Sam Example", Role.STAFF, True)
    assert "password_hash" not in {field.name for field in fields(user)}
    with pytest.raises(FrozenInstanceError):
        user.role = Role.ADMINISTRATOR


def test_damaged_hash_is_reported(storage: SqlStorage, service: SignInService) -> None:
    """It is not the fault of the person, and never a way in."""
    add_user(storage, "sam", password_hash="damaged")
    with pytest.raises(StorageError, match="because it is damaged"):
        service.sign_in("sam", PASSWORD)


# --- The pause -----------------------------------------------------------------------------


def expect_pause(try_it: Callable[[], object], remaining: timedelta, message: str) -> None:
    """Check that a try is refused, and that the user reads how long it takes."""
    with pytest.raises(SignInPausedError) as raised:
        try_it()
    assert raised.value.remaining == remaining
    assert str(raised.value) == f"Too many wrong passwords. Wait {message}, and try again."


@pytest.mark.parametrize("username", ["jane", "nobody", "not possible"])
def test_fifth_wrong_password_starts_a_pause(
    username: str,
    jane: SignedInUser,
    service: SignInService,
    hasher: SlowHasher,
    clock: FixedClock,
) -> None:
    """An unknown username gets the same pause, because its absence would tell something."""
    fail(lambda: service.sign_in(username, WRONG), count=5)
    hasher.calls = 0
    expect_pause(lambda: service.sign_in(username, PASSWORD), timedelta(seconds=30), "30 seconds")
    # Even the right password is not checked, so the time does not tell that it is right.
    assert hasher.calls == 0
    clock.move_forward(JUST_BEFORE)
    last = timedelta(microseconds=1)
    expect_pause(lambda: service.sign_in(username, PASSWORD), last, "1 second")


def test_right_password_works_at_the_end_of_the_pause(
    jane: SignedInUser, service: SignInService, clock: FixedClock
) -> None:
    """The count then starts again at zero."""
    fail(lambda: service.sign_in("jane", WRONG), count=5)
    clock.move_forward(timedelta(seconds=30))
    assert service.sign_in("Jane", PASSWORD) == jane
    fail(lambda: service.sign_in("jane", WRONG), count=5)


def test_four_wrong_passwords_are_no_problem(jane: SignedInUser, service: SignInService) -> None:
    """Only five in a row count."""
    for _ in range(3):
        fail(lambda: service.sign_in("jane", WRONG), count=4)
        assert service.sign_in("jane", PASSWORD) == jane


def test_each_further_wrong_password_starts_a_new_pause(
    jane: SignedInUser, service: SignInService, clock: FixedClock
) -> None:
    """Otherwise, five more tries would be free after every pause."""
    fail(lambda: service.sign_in("jane", WRONG), count=5)
    for _ in range(3):
        clock.move_forward(timedelta(seconds=30))
        fail(lambda: service.sign_in("jane", WRONG))
        expect_pause(lambda: service.sign_in("jane", PASSWORD), timedelta(seconds=30), "30 seconds")


def test_pause_is_not_extended_by_trying(
    jane: SignedInUser, service: SignInService, clock: FixedClock
) -> None:
    """Somebody who is impatient does not have to wait longer."""
    fail(lambda: service.sign_in("jane", WRONG), count=5)
    clock.move_forward(timedelta(seconds=20))
    expect_pause(lambda: service.sign_in("jane", WRONG), timedelta(seconds=10), "10 seconds")
    clock.move_forward(timedelta(seconds=10))
    assert service.sign_in("jane", PASSWORD) == jane


def test_pause_is_only_for_one_username(
    storage: SqlStorage, jane: SignedInUser, service: SignInService
) -> None:
    """A colleague can still use the same computer. Capital letters make no difference."""
    add_user(storage, "sam")
    for username in ("sam", "Sam", "SAM", " sam", "sam "):
        fail(lambda name=username: service.sign_in(name, WRONG))
    with pytest.raises(SignInPausedError):
        service.sign_in("sam", PASSWORD)
    assert service.sign_in("jane", PASSWORD) == jane


def test_clock_that_is_set_back_does_not_extend_the_pause(
    jane: SignedInUser, service: SignInService, clock: FixedClock
) -> None:
    """Windows corrects a wrong clock by itself, and nobody should wait for hours."""
    fail(lambda: service.sign_in("jane", WRONG), count=5)
    clock.move_forward(timedelta(hours=-5))
    assert service.sign_in("jane", PASSWORD) == jane


def test_right_password_of_a_turned_off_account_does_not_end_the_count(
    storage: SqlStorage, service: SignInService
) -> None:
    """It is no successful sign-in, and no wrong password either."""
    add_user(storage, "sam", is_active=False)
    fail(lambda: service.sign_in("sam", WRONG), count=4)
    fail(lambda: service.sign_in("sam", PASSWORD), count=3, message=TURNED_OFF)
    fail(lambda: service.sign_in("sam", WRONG))
    with pytest.raises(SignInPausedError):
        service.sign_in("sam", PASSWORD)


def test_tries_at_the_same_moment_are_counted(
    jane: SignedInUser, service: SignInService, hasher: SlowHasher
) -> None:
    """Many threads do not get more than five tries."""
    threads = 12
    everybody = threading.Barrier(threads, timeout=TOGETHER_SECONDS)
    hasher.calls = 0
    # Gives the other threads time to check as well.
    hasher.meanwhile = lambda: threading.Event().wait(0.005)

    def guess() -> None:
        """Try a wrong password together with all the others."""
        everybody.wait()
        with suppress(SignInError):
            service.sign_in("jane", WRONG)

    guesses = [threading.Thread(target=guess) for _ in range(threads)]
    for thread in guesses:
        thread.start()
    for thread in guesses:
        thread.join()
    assert hasher.calls == 5


# --- Confirming and changing a password ----------------------------------------------------


def test_password_can_be_confirmed(
    storage: SqlStorage, jane: SignedInUser, service: SignInService
) -> None:
    """The lock needs this. The answer shows what an administrator has changed since."""
    assert service.confirm_password(jane.id, PASSWORD) == jane
    change_user(storage, jane.id, full_name="Jane Other", role=Role.STAFF)
    user = service.confirm_password(jane.id, PASSWORD)
    assert (user.full_name, user.role) == ("Jane Other", Role.STAFF)
    fail(lambda: service.confirm_password(jane.id, WRONG), message="The password is not right.")
    change_user(storage, jane.id, is_active=False)
    fail(lambda: service.confirm_password(jane.id, PASSWORD), message=TURNED_OFF)


def test_all_ways_to_try_a_password_share_one_count(
    jane: SignedInUser, service: SignInService
) -> None:
    """The lock is no way around the pause of the sign-in."""
    wrong = "The password is not right."
    fail(lambda: service.sign_in("jane", WRONG), count=2)
    fail(lambda: service.confirm_password(jane.id, WRONG), count=2, message=wrong)
    fail(lambda: service.change_own_password(jane.id, WRONG, NEW), message=wrong)
    for try_it in (
        lambda: service.sign_in("jane", PASSWORD),
        lambda: service.confirm_password(jane.id, PASSWORD),
        lambda: service.change_own_password(jane.id, PASSWORD, NEW),
    ):
        expect_pause(try_it, timedelta(seconds=30), "30 seconds")


def test_password_can_be_changed(
    storage: SqlStorage, jane: SignedInUser, service: SignInService
) -> None:
    """Only the new one works afterwards, and it is not temporary any more."""
    change_user(storage, jane.id, must_change_password=True)
    assert service.change_own_password(jane.id, PASSWORD, NEW) == jane
    fail(lambda: service.sign_in("jane", PASSWORD))
    assert service.sign_in("jane", NEW) == jane
    assert jane.must_change_password is False


@pytest.mark.parametrize(
    ("new", "message"),
    [
        ("short", "Use at least 12 characters"),
        ("I am JANE and happy", "must not contain the username"),
        (PASSWORD, "must differ from the current one"),
        (PASSWORD.replace(" ", "\N{NO-BREAK SPACE}"), "must differ from the current one"),
    ],
    ids=["short", "username", "same", "same-from-another-keyboard"],
)
def test_bad_new_password_is_refused(
    new: str, message: str, storage: SqlStorage, jane: SignedInUser, service: SignInService
) -> None:
    """The old one stays, and no try is counted."""
    before = load_users(storage)
    for _ in range(6):
        with pytest.raises(InputError, match=message) as raised:
            service.change_own_password(jane.id, PASSWORD, new)
        assert raised.value.field == "password"
    assert load_users(storage) == before


def test_wrong_current_password_changes_nothing(
    storage: SqlStorage, jane: SignedInUser, service: SignInService
) -> None:
    """Somebody at an unlocked computer cannot take over the account."""
    before = load_users(storage)
    fail(
        lambda: service.change_own_password(jane.id, WRONG, NEW),
        message="The password is not right.",
    )
    change_user(storage, jane.id, is_active=False)
    fail(lambda: service.change_own_password(jane.id, PASSWORD, NEW), message=TURNED_OFF)
    assert load_users(storage)[0].value.password_hash == before[0].value.password_hash


def test_password_that_was_reset_meanwhile_is_kept(
    storage: SqlStorage, jane: SignedInUser, service: SignInService, hasher: SlowHasher
) -> None:
    """An administrator could have done this because somebody else knows the old one."""
    reset = PasswordHasher(LOW_COST).hash("chosen by someone else")
    hasher.meanwhile = lambda: change_user(storage, jane.id, password_hash=reset)
    with pytest.raises(StaleRecordError):
        service.change_own_password(jane.id, PASSWORD, NEW)
    assert load_users(storage)[0].value.password_hash == reset


def test_unknown_id_is_reported(service: SignInService) -> None:
    """Users are never deleted, so this is no normal case."""
    with pytest.raises(RecordNotFoundError):
        service.confirm_password(uuid4(), PASSWORD)
    with pytest.raises(RecordNotFoundError):
        service.change_own_password(uuid4(), PASSWORD, NEW)


# --- Stronger hashes -----------------------------------------------------------------------


@pytest.fixture(name="stronger")
def stronger_fixture(storage: SqlStorage, clock: FixedClock) -> SignInService:
    """Return the service of a later version, which calculates more."""
    return SignInService(storage, SlowHasher(NEXT_COST), clock)


def test_old_hash_is_replaced_after_signing_in(
    storage: SqlStorage, jane: SignedInUser, stronger: SignInService
) -> None:
    """Only then is the password known. It happens once, and changes nothing else."""
    (before,) = load_users(storage)
    fail(lambda: stronger.sign_in("jane", WRONG))
    assert load_users(storage) == [before]
    for _ in range(2):
        assert stronger.sign_in("jane", PASSWORD) == jane
        (after,) = load_users(storage)
        assert after.row_version == before.row_version + 1
    assert after.value.password_hash.startswith(f"scrypt${NEXT_COST}$")
    assert replace(after.value, password_hash=before.value.password_hash) == before.value


def test_sign_in_works_when_the_hash_cannot_be_replaced(
    storage: SqlStorage,
    jane: SignedInUser,
    stronger: SignInService,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The old one is still good enough for today."""

    def refuse() -> None:
        """Behave like a database that another window keeps busy."""
        raise StorageError("Another Lumara window is saving.")

    monkeypatch.setattr(storage, "write", refuse)
    assert stronger.sign_in("jane", PASSWORD) == jane
    assert "was not strengthened" in caplog.text


# --- Other windows, and the log ------------------------------------------------------------


def test_database_is_free_while_a_hash_is_calculated(
    tmp_path: Path,
    clock: FixedClock,
    service: SignInService,
    hasher: SlowHasher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A colleague can save during this time. Otherwise, this test would wait and then fail."""
    monkeypatch.setattr(connection_module, "BUSY_WAIT_SECONDS", 0.1)
    saved = []
    with open_lumara(tmp_path / "lumara.db", clock) as other:

        def save() -> None:
            """Save in another window."""
            with other.write():
                saved.append(True)

        later = SlowHasher(NEXT_COST)
        hasher.meanwhile = later.meanwhile = save
        jane = service.create_first_administrator("jane", "Jane Example", PASSWORD)
        service.sign_in("jane", PASSWORD)
        service.confirm_password(jane.id, PASSWORD)
        service.change_own_password(jane.id, PASSWORD, NEW)
        # Also while an old hash is replaced.
        SignInService(other, later, clock).sign_in("jane", NEW)
    assert len(saved) == 7


def test_log_names_users_only_by_their_id(
    storage: SqlStorage, service: SignInService, clock: FixedClock, caplog: pytest.LogCaptureFixture
) -> None:
    """A password that was typed into the wrong field does not end up in a file."""
    caplog.set_level(logging.DEBUG)
    jane = service.create_first_administrator("jane", "Jane Example", PASSWORD)
    sam = add_user(storage, "sam", is_active=False)
    service.sign_in("jane", PASSWORD)
    fail(lambda: service.sign_in(PASSWORD, "jane"))
    fail(lambda: service.sign_in("sam", PASSWORD), message=TURNED_OFF)
    service.confirm_password(jane.id, PASSWORD)
    service.change_own_password(jane.id, PASSWORD, NEW)
    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
        ("INFO", f"Created the first administrator {jane.id}"),
        ("INFO", f"User {jane.id} signed in"),
        ("WARNING", "A sign-in failed"),
        ("WARNING", f"User {sam.id} is turned off and tried to sign in"),
        ("INFO", f"User {jane.id} confirmed the password"),
        ("INFO", f"User {jane.id} changed the password"),
    ]
    # The real log shows the IDs too, and does not replace them.
    lines = [SafeFormatter().format(record) for record in caplog.records]
    assert lines[1].endswith(f"lumara.engine.sign_in User {jane.id} signed in")


def test_service_shows_no_secret(jane: SignedInUser, service: SignInService) -> None:
    """An error report can contain the text of any object."""
    fail(lambda: service.sign_in(WRONG, PASSWORD))
    shown = "".join(repr(part) for part in (service, *vars(service).values()))
    assert WRONG not in shown + repr(vars(service._wrong))
    assert PASSWORD not in shown
