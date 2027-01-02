"""The people who can sign in to Lumara."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from enum import Enum

from lumara.engine.input_errors import InputError

# Long enough for nearly every email address, which many people use as their username.
MAX_USERNAME_LENGTH = 50
# Room for several given and family names. A longer text was probably pasted by mistake.
MAX_FULL_NAME_LENGTH = 100

USERNAME_SYMBOLS = ".-_@"
# Unicode categories. Many languages, such as Hindi, write vowels as marks beside a letter.
LETTER_OR_MARK = ("L", "M")
DECIMAL_DIGIT = "Nd"
# Control characters, and halves of a character that no database can store.
UNUSABLE = frozenset({"Cc", "Cs"})


class Role(Enum):
    """What a user may do in Lumara."""

    ADMINISTRATOR = "administrator"
    STAFF = "staff"


@dataclass(frozen=True)
class User:
    """Someone who can sign in.

    Attributes:
        username: For the sign-in, as `check_username` returns it. No two users have the same.
        full_name: What other people see, such as "Jane Example".
        role: What the user may do.
        password_hash: Proves a password without containing it. `repr` leaves it out, so that it
            cannot reach a log by accident.
        must_change_password: Somebody else has chosen the password.
        is_active: False after the person has left. A user is never deleted, because records name
            their owner.
    """

    username: str
    full_name: str
    role: Role
    password_hash: str = field(repr=False)
    must_change_password: bool
    is_active: bool

    def __post_init__(self) -> None:
        """Refuse a username in another spelling.

        The database compares usernames letter by letter. "Jane" and "jane" would be two users
        there, and nobody could sign in as "Jane".

        Raises:
            ValueError: If the username did not come from `check_username`.
        """
        if _clean_username(self.username) != self.username:
            raise ValueError("A username must be stored as check_username returns it")


def check_username(text: str) -> str:
    """Return a username in the one spelling that Lumara stores and looks for.

    Args:
        text: What the user has typed. Capital letters and spaces around it do not matter.

    Raises:
        InputError: If this cannot be a username.
    """
    username = _clean_username(text)
    if not username:
        raise InputError("username", "Enter a username.")
    if len(username) > MAX_USERNAME_LENGTH:
        message = f"A username can have at most {MAX_USERNAME_LENGTH} characters."
        raise InputError("username", message)
    if not all(_fits_username(character) for character in username):
        message = "A username can have only letters, digits, and . - _ @, but no spaces."
        raise InputError("username", message)
    return username


def check_full_name(text: str) -> str:
    """Return a full name without needless spaces.

    Args:
        text: What the user has typed. A tab or a new line, which can come from a spreadsheet,
            counts as a space.

    Raises:
        InputError: If this cannot be a name.
    """
    full_name = " ".join(unicodedata.normalize("NFKC", text).split())
    if not full_name:
        raise InputError("full_name", "Enter a full name.")
    if len(full_name) > MAX_FULL_NAME_LENGTH:
        message = f"A full name can have at most {MAX_FULL_NAME_LENGTH} characters."
        raise InputError("full_name", message)
    if any(unicodedata.category(character) in UNUSABLE for character in full_name):
        message = "This name has a character that cannot be shown. Type the name again."
        raise InputError("full_name", message)
    return full_name


def _clean_username(text: str) -> str:
    """Return the same text for every way to type one username.

    NFKC gives one form to characters that look the same, such as an "ü" that some keyboards send
    as two characters. It is needed again after `casefold`, which can take such a character apart.
    Otherwise, a username that is checked twice could change.
    """
    folded = unicodedata.normalize("NFKC", text).strip().casefold()
    return unicodedata.normalize("NFKC", folded)


def _fits_username(character: str) -> bool:
    """Return whether a username can have this character."""
    category = unicodedata.category(character)
    return (
        category.startswith(LETTER_OR_MARK)
        or category == DECIMAL_DIGIT
        or character in USERNAME_SYMBOLS
    )
