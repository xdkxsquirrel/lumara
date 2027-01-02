"""Finds out who is using Lumara.

ADR-0004 explains the rules. Nothing here writes a password, a hash, or a typed username to the
log, because people sometimes type their password into the field for the username.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from lumara.engine.input_errors import InputError
from lumara.engine.models.users import Role, User, check_full_name, check_username
from lumara.engine.passwords import PasswordHasher, check_new_password, normalize_password
from lumara.engine.ports.clock import Clock
from lumara.engine.ports.storage import Storage
from lumara.engine.records import StorageError, Stored

LOG = logging.getLogger(__name__)

# Enough for Caps Lock, an old password, and a few slips.
MAX_WRONG_PASSWORDS = 5
# Only 120 tries an hour are left, and a person who really forgot can still wait for it.
PAUSE = timedelta(seconds=30)

ONE_SECOND = timedelta(seconds=1)

WRONG_SIGN_IN = "The username or the password is not right."
WRONG_PASSWORD = "The password is not right."


class SignInError(Exception):
    """Somebody could not prove who they are. The message is for the user."""


class SignInPausedError(SignInError):
    """There were too many wrong passwords, so even the right one does not help right now."""

    def __init__(self, remaining: timedelta) -> None:
        """Say how long the user has to wait.

        Args:
            remaining: The time until the next try, which the window can use too.
        """
        # Rounded up, because a try after the named time has to work.
        seconds = -(-remaining // ONE_SECOND)
        unit = "second" if seconds == 1 else "seconds"
        super().__init__(f"Too many wrong passwords. Wait {seconds} {unit}, and try again.")
        self.remaining = remaining


class AlreadySetUpError(SignInError):
    """There is a user already, so nobody can become the first administrator any more."""

    def __init__(self) -> None:
        super().__init__("Lumara was already set up in another window. Sign in instead.")


@dataclass(frozen=True)
class SignedInUser:
    """The person who is using Lumara. Windows receive this, so it has no password hash.

    Attributes:
        id: The ID of the user.
        username: What the person signs in with.
        full_name: What other people see.
        role: What the person may do. It can change while Lumara is open, so a service loads the
            user again before it changes anything.
        must_change_password: Whether the person has to choose a new password first.
    """

    id: UUID
    username: str
    full_name: str
    role: Role
    must_change_password: bool


class SignInService:
    """Checks passwords, and creates the first administrator.

    Every method may run on a background thread, and most take a noticeable time.

    Args:
        storage: Where the users are.
        hasher: Creates and checks the stored form of passwords.
        clock: Measures the pause after too many wrong passwords.
    """

    def __init__(self, storage: Storage, hasher: PasswordHasher, clock: Clock) -> None:
        self._storage = storage
        self._hasher = hasher
        self._wrong = _WrongPasswords(clock)
        # Two checks at the same moment could both count as the fifth one.
        self._one_at_a_time = threading.Lock()

    def needs_setup(self) -> bool:
        """Return whether Lumara has no user at all.

        Raises:
            StorageError: If the users cannot be read.
        """
        with self._storage.read() as view:
            return not view.find(User)

    def create_first_administrator(
        self, username: str, full_name: str, password: str
    ) -> SignedInUser:
        """Create the person who sets up Lumara, and sign them in.

        Raises:
            InputError: If a field cannot be accepted.
            AlreadySetUpError: If there is a user already.
            StorageError: If the user cannot be saved.
        """
        username, full_name = check_username(username), check_full_name(full_name)
        check_new_password(password, username)
        password_hash = self._hasher.hash(password)
        user = User(username, full_name, Role.ADMINISTRATOR, password_hash, False, True)
        with self._storage.write() as work:
            # Another window could have created somebody since this one has opened its page.
            if work.find(User):
                raise AlreadySetUpError
            record = work.add(user)
        LOG.info("Created the first administrator %s", record.id)
        return _signed_in(record)

    def sign_in(self, username: str, password: str) -> SignedInUser:
        """Return the user with this username and password.

        Raises:
            SignInError: If there is no such user, the password is wrong, or the account is turned
                off. The first two cannot be told apart.
            SignInPausedError: If there were too many wrong passwords.
            StorageError: If the users cannot be read.
        """
        name = _possible_username(username)
        with self._storage.read() as view:
            found = view.find(User, username=name)
        record = self._check(name, found[0] if found else None, password, WRONG_SIGN_IN)
        self._strengthen(record, password)
        LOG.info("User %s signed in", record.id)
        return _signed_in(record)

    def confirm_password(self, user_id: UUID, password: str) -> SignedInUser:
        """Make sure that the person at the computer is still the one who has signed in.

        Raises:
            SignInError: If the password is wrong or the account is turned off.
            SignInPausedError: If there were too many wrong passwords.
            StorageError: If the user cannot be read.
        """
        record = self._load(user_id)
        self._check(record.value.username, record, password, WRONG_PASSWORD)
        LOG.info("User %s confirmed the password", record.id)
        return _signed_in(record)

    def change_own_password(self, user_id: UUID, current: str, new: str) -> SignedInUser:
        """Replace the password of the person who is signed in.

        Raises:
            InputError: If the new password cannot be accepted.
            SignInError: If the current password is wrong or the account is turned off.
            SignInPausedError: If there were too many wrong passwords.
            StorageError: If the user cannot be saved.
        """
        record = self._load(user_id)
        check_new_password(new, record.value.username)
        if normalize_password(new) == normalize_password(current):
            raise InputError("password", "The new password must differ from the current one.")
        self._check(record.value.username, record, current, WRONG_PASSWORD)
        changed = replace(
            record.value, password_hash=self._hasher.hash(new), must_change_password=False
        )
        with self._storage.write() as work:
            # Fails if an administrator has just set another password.
            record = work.save(replace(record, value=changed))
        LOG.info("User %s changed the password", record.id)
        return _signed_in(record)

    def _load(self, user_id: UUID) -> Stored[User]:
        """Return the record of a user, or raise `RecordNotFoundError`."""
        with self._storage.read() as view:
            return view.get(User, user_id)

    def _check(
        self, name: str, record: Stored[User] | None, password: str, message: str
    ) -> Stored[User]:
        """Return the record if the password belongs to it and the account is turned on.

        Args:
            name: Whose wrong passwords are counted.
            record: The user, or None if nobody has this username.
            password: What was typed.
            message: What the user reads after a wrong password.

        Raises:
            SignInError: In every other case.
        """
        with self._one_at_a_time:
            self._wrong.refuse_during_pause(name)
            # An unknown username takes as long as a wrong password.
            stored = self._hasher.decoy() if record is None else record.value.password_hash
            is_right = self._hasher.verify(password, stored)
            if record is None or not is_right:
                self._wrong.add(name)
                LOG.warning("A sign-in failed")
                raise SignInError(message)
            # Only somebody who knows the password learns that the account exists.
            if not record.value.is_active:
                LOG.warning("User %s is turned off and tried to sign in", record.id)
                raise SignInError("This account is turned off. Ask an administrator.")
            self._wrong.forget(name)
        return record

    def _strengthen(self, record: Stored[User], password: str) -> None:
        """Replace a hash that an earlier version of Lumara has made with less work."""
        if not self._hasher.needs_update(record.value.password_hash):
            return
        stronger = replace(record.value, password_hash=self._hasher.hash(password))
        try:
            with self._storage.write() as work:
                work.save(replace(record, value=stronger))
        except StorageError:
            # The old hash still works, and the next sign-in tries it again.
            LOG.warning("The password of user %s was not strengthened", record.id, exc_info=True)


@dataclass(frozen=True)
class _Tries:
    """The wrong passwords for one username since the last right one."""

    count: int
    last: datetime


class _WrongPasswords:
    """Counts wrong passwords, and starts a pause after too many.

    The count is only in memory. ADR-0004 explains why.
    """

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._tries: dict[str, _Tries] = {}

    def refuse_during_pause(self, name: str) -> None:
        """Raise `SignInPausedError` while there is a pause for a username."""
        tries = self._tries.get(name)
        if tries is None or tries.count < MAX_WRONG_PASSWORDS:
            return
        passed = self._clock.now() - tries.last
        # The time is negative when the clock of the computer was set back. The pause is then over,
        # because it could otherwise last for hours.
        if timedelta(0) <= passed < PAUSE:
            raise SignInPausedError(PAUSE - passed)

    def add(self, name: str) -> None:
        """Count a wrong password. From the fifth one on, each starts a new pause."""
        earlier = self._tries.get(name)
        count = earlier.count if earlier else 0
        self._tries[name] = _Tries(count + 1, self._clock.now())

    def forget(self, name: str) -> None:
        """Start again at zero."""
        self._tries.pop(name, None)


def _possible_username(text: str) -> str:
    """Return the username to look for, or an empty one if nobody can have it.

    All impossible usernames then share one count, and what was typed is not kept in memory.
    """
    try:
        return check_username(text)
    except InputError:
        return ""


def _signed_in(record: Stored[User]) -> SignedInUser:
    """Return what the rest of Lumara may know about a user."""
    user = record.value
    return SignedInUser(
        record.id, user.username, user.full_name, user.role, user.must_change_password
    )
