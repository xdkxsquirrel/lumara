"""Lets administrators manage the people who can sign in.

Nobody can change their own role or turn off their own account. Whoever makes a change is therefore
still an active administrator afterwards, and Lumara can never be left without one.
"""

from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass, replace
from uuid import UUID

from lumara.engine.input_errors import InputError
from lumara.engine.models.users import Role, User, check_full_name, check_username
from lumara.engine.passwords import PasswordHasher, check_new_password
from lumara.engine.permissions import Permission, load_user_with
from lumara.engine.ports.storage import ReadTransaction, Storage, WriteTransaction
from lumara.engine.records import StaleRecordError, Stored

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class UserSummary:
    """A user as administrators see them. Windows receive this, so it has no password hash.

    Attributes:
        id: The ID of the user.
        row_version: Which version this is, so that nobody overwrites a newer one.
        username: What the person signs in with.
        full_name: What other people see.
        role: What the person may do.
        is_active: Whether the person can sign in.
        must_change_password: Whether the password is a temporary one.
    """

    id: UUID
    row_version: int
    username: str
    full_name: str
    role: Role
    is_active: bool
    must_change_password: bool


class UserService:
    """Lists, adds, and changes users for an administrator.

    Every method needs `Permission.MANAGE_USERS`, and raises `PermissionDeniedError` without it.
    Its first argument is the ID of the person who is signed in. No method deletes a user, because
    records name their owner.

    Args:
        storage: Where the users are.
        hasher: Creates the stored form of passwords. This takes a noticeable time, so the methods
            with a password belong on a background thread.
    """

    def __init__(self, storage: Storage, hasher: PasswordHasher) -> None:
        self._storage = storage
        self._hasher = hasher

    def list_users(self, actor_id: UUID) -> list[UserSummary]:
        """Return all users by name. Those whose account is turned off come last.

        Raises:
            PermissionDeniedError: If the person who asks may not manage users.
            StorageError: If the users cannot be read.
        """
        with self._storage.read() as view:
            load_user_with(view, actor_id, Permission.MANAGE_USERS)
            users = [_summary(record) for record in view.find(User)]
        return sorted(users, key=_place_in_list)

    def add_user(
        self, actor_id: UUID, username: str, full_name: str, role: Role, password: str
    ) -> UserSummary:
        """Add somebody, who has to choose another password at the first sign-in.

        Raises:
            InputError: If a field cannot be accepted, or somebody else has this username.
            PermissionDeniedError: If the person who asks may not manage users.
            StorageError: If the user cannot be saved.
        """
        username, full_name = check_username(username), check_full_name(full_name)
        check_new_password(password, username)
        # Before the transaction, because other windows would have to wait.
        password_hash = self._hasher.hash(password)
        user = User(username, full_name, role, password_hash, True, True)
        with self._storage.write() as work:
            load_user_with(work, actor_id, Permission.MANAGE_USERS)
            _refuse_taken_username(work, username, None)
            record = work.add(user)
        LOG.info("User %s added user %s: %s", actor_id, record.id, role)
        return _summary(record)

    def change_user(self, actor_id: UUID, changed: UserSummary) -> UserSummary:
        """Save the username, the full name, and the role.

        Args:
            actor_id: The person who is signed in.
            changed: A copy of what this service has returned, with other values. The two fields
                about the account and the password have methods of their own, and are ignored here.

        Raises:
            InputError: If a field cannot be accepted, somebody else has this username, or this is
                the own role.
            PermissionDeniedError: If the person who asks may not manage users.
            StaleRecordError: If somebody else has changed the user.
            StorageError: If the user cannot be saved.
        """
        username, full_name = check_username(changed.username), check_full_name(changed.full_name)
        with self._storage.write() as work:
            record = _load_for_change(work, actor_id, changed)
            if record.id == actor_id and changed.role is not record.value.role:
                message = "You cannot change your own role. Ask another administrator."
                raise InputError("role", message)
            _refuse_taken_username(work, username, record.id)
            user = replace(record.value, username=username, full_name=full_name, role=changed.role)
            record = work.save(replace(record, value=user))
        LOG.info("User %s changed user %s: %s", actor_id, record.id, user.role)
        return _summary(record)

    def set_active(self, actor_id: UUID, user: UserSummary, active: bool) -> UserSummary:
        """Turn an account on or off. Without it, the person can neither sign in nor unlock.

        Raises:
            InputError: If somebody wants to turn off their own account.
            PermissionDeniedError: If the person who asks may not manage users.
            StaleRecordError: If somebody else has changed the user.
            StorageError: If the user cannot be saved.
        """
        with self._storage.write() as work:
            record = _load_for_change(work, actor_id, user)
            if record.id == actor_id and not active:
                message = "You cannot turn off your own account. Ask another administrator."
                raise InputError("is_active", message)
            record = work.save(replace(record, value=replace(record.value, is_active=active)))
        if active:
            LOG.info("User %s turned on user %s", actor_id, record.id)
        else:
            LOG.info("User %s turned off user %s", actor_id, record.id)
        return _summary(record)

    def reset_password(self, actor_id: UUID, user: UserSummary, password: str) -> UserSummary:
        """Set a temporary password for somebody who has forgotten their own.

        Raises:
            InputError: If the password cannot be accepted.
            PermissionDeniedError: If the person who asks may not manage users.
            StaleRecordError: If somebody else has changed the user.
            StorageError: If the user cannot be saved.
        """
        check_new_password(password, user.username)
        password_hash = self._hasher.hash(password)
        with self._storage.write() as work:
            record = _load_for_change(work, actor_id, user)
            changed = replace(record.value, password_hash=password_hash, must_change_password=True)
            record = work.save(replace(record, value=changed))
        LOG.info("User %s reset the password of user %s", actor_id, record.id)
        return _summary(record)


def _load_for_change(
    transaction: WriteTransaction, actor_id: UUID, user: UserSummary
) -> Stored[User]:
    """Return the record of a user, if the person who asks has seen its newest version.

    Raises:
        PermissionDeniedError: If the person who asks may not manage users.
        StaleRecordError: If somebody else has changed the user.
    """
    load_user_with(transaction, actor_id, Permission.MANAGE_USERS)
    record = transaction.get(User, user.id)
    if record.row_version != user.row_version:
        raise StaleRecordError(User, user.id)
    return record


def _refuse_taken_username(
    transaction: ReadTransaction, username: str, own_id: UUID | None
) -> None:
    """Raise `InputError` if somebody else has a username.

    The database would refuse it too, but could not say which field is wrong.

    Args:
        transaction: The one that also saves the user.
        username: The new username, as `check_username` returns it.
        own_id: The user who may have it already, or None for a new one.
    """
    if any(record.id != own_id for record in transaction.find(User, username=username)):
        message = (
            "Another user has this username. It can also belong to an account that is turned off."
        )
        raise InputError("username", message)


def _place_in_list(user: UserSummary) -> tuple[bool, str, str]:
    """Return what the list is sorted by. The username decides between two equal names."""
    # NFKD splits "é" into its letter and its accent. Without the accent, "Élodie" comes before
    # "Emil". Otherwise, it would come after "Zoe".
    parts = unicodedata.normalize("NFKD", user.full_name.casefold())
    name = "".join(part for part in parts if not unicodedata.combining(part))
    return not user.is_active, name, user.username


def _summary(record: Stored[User]) -> UserSummary:
    """Return what an administrator may know about a user."""
    user = record.value
    return UserSummary(
        id=record.id,
        row_version=record.row_version,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
    )
