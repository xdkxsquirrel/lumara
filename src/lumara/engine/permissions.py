"""Decides who may do what in Lumara.

A service asks here in the same transaction that it also saves with. The role that somebody had at
the sign-in is not enough, because an administrator can change it while Lumara is open.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from enum import Enum
from uuid import UUID

from lumara.engine.models.users import Role, User
from lumara.engine.ports.storage import ReadTransaction
from lumara.engine.records import RecordNotFoundError, Stored

LOG = logging.getLogger(__name__)


class Permission(Enum):
    """Something that not everybody may do."""

    MANAGE_USERS = "manage users"


# Who is not listed is refused, so a new role can do nothing until somebody decides it here.
ALLOWED_ROLES: Mapping[Permission, frozenset[Role]] = {
    Permission.MANAGE_USERS: frozenset({Role.ADMINISTRATOR}),
}


class PermissionDeniedError(Exception):
    """Somebody wanted to do something that they may not do. The message is for the user."""

    def __init__(self) -> None:
        super().__init__("You do not have the permission to do this. Ask an administrator.")


def allows(role: Role, permission: Permission) -> bool:
    """Return whether everybody with this role has a permission."""
    return role in ALLOWED_ROLES[permission]


def load_user_with(
    transaction: ReadTransaction, user_id: UUID, permission: Permission
) -> Stored[User]:
    """Return the person who wants to do something, if they may do it right now.

    Args:
        transaction: The one that also makes the change.
        user_id: The ID of the person who is signed in.
        permission: What is needed.

    Raises:
        PermissionDeniedError: If the person lacks the permission, is turned off, or does not exist.
        StorageError: If the users cannot be read.
    """
    record = _load_active(transaction, user_id)
    if record is None or not allows(record.value.role, permission):
        LOG.warning("User %s was refused: %s", user_id, permission)
        raise PermissionDeniedError
    return record


def _load_active(transaction: ReadTransaction, user_id: UUID) -> Stored[User] | None:
    """Return a user whose account is turned on, or None."""
    try:
        record = transaction.get(User, user_id)
    except RecordNotFoundError:
        # Nobody is ever deleted, so this is the ID of a user in another database.
        return None
    return record if record.value.is_active else None
