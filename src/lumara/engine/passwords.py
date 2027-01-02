"""Turns passwords into text that proves them without containing them.

ADR-0004 explains the chosen method and its numbers.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import unicodedata
from dataclasses import dataclass, field

from lumara.engine.input_errors import InputError
from lumara.engine.records import StorageError

# OWASP recommends these three numbers. Each try then needs 128 MB and about 0.3 seconds. One person
# hardly notices that, but it stops somebody who wants to try millions of passwords.
DEFAULT_COST = 2**17
BLOCK_SIZE = 8
PARALLEL = 1
# The minimum of NIST SP 800-132. Two users then never have the same salt.
SALT_BYTES = 16
# Nobody can guess 32 bytes, and scrypt calculates this many in one step.
KEY_BYTES = 32
# Eight times what Lumara needs now. A damaged number could otherwise ask for all memory.
MAX_MEMORY_BYTES = 2**30

# The name of the method, its three numbers, the salt, and the key.
STORED_FORM = re.compile(
    r"scrypt\$([0-9]{1,9})\$([0-9]{1,3})\$([0-9]{1,3})"
    rf"\$((?:[0-9a-f]{{2}})+)\$([0-9a-f]{{{2 * KEY_BYTES}}})"
)

# Long enough that most people choose a few words, instead of one word with a number behind it.
MIN_PASSWORD_LENGTH = 12
# More than anybody types. A longer text was probably pasted by mistake.
MAX_PASSWORD_LENGTH = 200
# Refuses "aaaaaaaaaaaa" and "121212121212", but hardly any real sentence.
MIN_DIFFERENT_CHARACTERS = 5
# A shorter username is part of many normal words, such as "ed" of "red".
MIN_USERNAME_TO_AVOID = 4


@dataclass(frozen=True)
class _StoredHash:
    """The parts of a stored text. `repr` leaves out those that help to guess the password."""

    cost: int
    block_size: int
    parallel: int
    salt: bytes = field(repr=False)
    key: bytes = field(repr=False)

    @property
    def work(self) -> int:
        """How much there is to calculate for each try."""
        return self.cost * self.block_size * self.parallel

    def text(self) -> str:
        """Return the text to store."""
        numbers = f"{self.cost}${self.block_size}${self.parallel}"
        return f"scrypt${numbers}${self.salt.hex()}${self.key.hex()}"


class PasswordHasher:
    """Creates and checks the stored form of a password.

    Each call takes a noticeable time, so it belongs on a background thread and outside of a
    transaction.

    Args:
        cost: How much there is to calculate, as a power of 2. Tests use a low one.
    """

    def __init__(self, cost: int = DEFAULT_COST) -> None:
        self._cost = cost

    def hash(self, password: str) -> str:
        """Return the text to store for a new password. It is another one each time."""
        salt = secrets.token_bytes(SALT_BYTES)
        key = _calculate(password, salt, (self._cost, BLOCK_SIZE, PARALLEL))
        return self._stored(salt, key)

    def verify(self, password: str, stored: str) -> bool:
        """Return whether a password belongs to a stored text.

        Raises:
            StorageError: If Lumara did not write this text.
        """
        parts = _parse(stored)
        try:
            key = _calculate(password, parts.salt, (parts.cost, parts.block_size, parts.parallel))
        except ValueError:
            # Such as a cost that is not a power of 2.
            raise _unreadable() from None
        # Takes the same time for each wrong key, so that the time tells nothing about it.
        return hmac.compare_digest(key, parts.key)

    def needs_update(self, stored: str) -> bool:
        """Return whether a stored text is easier to guess than a new one would be.

        Raises:
            StorageError: If Lumara did not write this text.
        """
        return _parse(stored).work < self._cost * BLOCK_SIZE * PARALLEL

    def decoy(self) -> str:
        """Return a text that no password belongs to, and that takes as long to check.

        It is for a username that does not exist. Without it, a quick answer would tell which
        usernames do.
        """
        return self._stored(secrets.token_bytes(SALT_BYTES), secrets.token_bytes(KEY_BYTES))

    def _stored(self, salt: bytes, key: bytes) -> str:
        """Return the text to store, with the numbers of this hasher."""
        return _StoredHash(self._cost, BLOCK_SIZE, PARALLEL, salt, key).text()


def check_new_password(password: str, username: str) -> None:
    """Refuse a password that is easy to guess.

    There is no rule for digits or symbols, because people then choose patterns such as
    "Password1!". Spaces count like other characters.

    Args:
        password: What the user has typed.
        username: The username, as `check_username` returns it.

    Raises:
        InputError: For the field "password". The message says what to change.
    """
    normal = normalize_password(password)
    if len(normal) < MIN_PASSWORD_LENGTH:
        message = f"Use at least {MIN_PASSWORD_LENGTH} characters, such as a few words in a row."
    elif len(normal) > MAX_PASSWORD_LENGTH:
        message = f"A password can have at most {MAX_PASSWORD_LENGTH} characters."
    elif len(set(normal)) < MIN_DIFFERENT_CHARACTERS:
        message = f"Use at least {MIN_DIFFERENT_CHARACTERS} different characters."
    elif len(username) >= MIN_USERNAME_TO_AVOID and username in _without_case(normal):
        message = "The password must not contain the username."
    else:
        return
    raise InputError("password", message)


def normalize_password(password: str) -> str:
    """Return the same text for every keyboard. Some send an "ü" as two characters."""
    return unicodedata.normalize("NFKC", password)


def _without_case(text: str) -> str:
    """Return a text in the spelling of usernames."""
    return unicodedata.normalize("NFKC", text.casefold())


def _parse(stored: str) -> _StoredHash:
    """Return the parts of a stored text.

    Raises:
        StorageError: If Lumara did not write this text.
    """
    match = STORED_FORM.fullmatch(stored)
    if match is None:
        raise _unreadable()
    cost, block_size, parallel = (int(number) for number in match.groups()[:3])
    salt, key = (bytes.fromhex(part) for part in match.groups()[3:])
    if _memory(cost, block_size, parallel) > MAX_MEMORY_BYTES:
        raise _unreadable()
    return _StoredHash(cost, block_size, parallel, salt, key)


def _calculate(password: str, salt: bytes, numbers: tuple[int, int, int]) -> bytes:
    """Return the key for a password.

    Args:
        password: What the user has typed.
        salt: The random part.
        numbers: The cost, the block size, and how many parts could be calculated together.

    Raises:
        ValueError: If scrypt does not allow these numbers.
    """
    cost, block_size, parallel = numbers
    return hashlib.scrypt(
        # A text field can also give half of an emoji. It is no reason to fail.
        normalize_password(password).encode("utf-8", "surrogatepass"),
        salt=salt,
        n=cost,
        r=block_size,
        p=parallel,
        # OpenSSL refuses more than 32 MB unless it is told the real amount.
        maxmem=_memory(cost, block_size, parallel),
        dklen=KEY_BYTES,
    )


def _memory(cost: int, block_size: int, parallel: int) -> int:
    """Return how many bytes OpenSSL needs for a calculation."""
    return 128 * block_size * (cost + parallel + 2)


def _unreadable() -> StorageError:
    """Return the error for a stored text that cannot be used. It does not repeat the text."""
    return StorageError("Lumara cannot read a password in its database, because it is damaged.")
