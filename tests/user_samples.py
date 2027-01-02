"""Made-up users, and what a test needs to change them behind the back of a service."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

from lumara.engine.models.users import Role, User
from lumara.engine.passwords import PasswordHasher
from lumara.engine.ports.storage import Storage
from lumara.engine.records import Stored

# The lowest number that scrypt allows, so that the tests are fast.
LOW_COST = 2
PASSWORD = "correct horse battery"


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


def add_user(storage: Storage, username: str, **changes: object) -> Stored[User]:
    """Save another user with the usual password."""
    password_hash = PasswordHasher(LOW_COST).hash(PASSWORD)
    user = User(username, "Sam Example", Role.STAFF, password_hash, False, True)
    with storage.write() as work:
        return work.add(replace(user, **changes))


def change_user(storage: Storage, user_id: UUID, **changes: object) -> None:
    """Change a user like an administrator in another window does."""
    with storage.write() as work:
        record = work.get(User, user_id)
        work.save(replace(record, value=replace(record.value, **changes)))


def load_users(storage: Storage) -> list[Stored[User]]:
    """Return all users."""
    with storage.read() as view:
        return view.find(User)
