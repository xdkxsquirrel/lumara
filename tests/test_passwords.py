"""Checks that only the right password fits, and that easy passwords are refused."""

from __future__ import annotations

import hashlib
import traceback
from typing import Any

import pytest

from lumara.engine.input_errors import InputError
from lumara.engine.passwords import (
    DEFAULT_COST,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    PasswordHasher,
    check_new_password,
)
from lumara.engine.records import StorageError

# The lowest number that scrypt allows, so that the tests are fast.
LOW_COST = 2
PASSWORD = "correct horse battery"
SALT, KEY = "ab" * 16, "cd" * 32


@pytest.fixture(name="calculations")
def calculations_fixture(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Return the numbers of each calculation, which still happens."""
    calls: list[dict[str, Any]] = []
    original = hashlib.scrypt

    def scrypt(password: bytes, **numbers: Any) -> bytes:
        """Note the numbers, and calculate as usual."""
        calls.append(numbers)
        return original(password, **numbers)

    monkeypatch.setattr(hashlib, "scrypt", scrypt)
    return calls


# --- Stored passwords ----------------------------------------------------------------------


def test_lumara_uses_the_recommended_numbers(calculations: list[dict[str, Any]]) -> None:
    """This is the only test with the real cost. OWASP recommends these numbers."""
    hasher = PasswordHasher()
    stored = hasher.hash(PASSWORD)
    assert hasher.verify(PASSWORD, stored)
    assert DEFAULT_COST == 131_072
    for numbers in calculations:
        assert [numbers[name] for name in ("n", "r", "p", "dklen")] == [131_072, 8, 1, 32]
        assert len(numbers["salt"]) == 16
    assert len(calculations) == 2


def test_stored_text_does_not_contain_the_password() -> None:
    """It has the numbers, so that a later version can still check it."""
    stored = PasswordHasher(16).hash(PASSWORD)
    method, *numbers, salt, key = stored.split("$")
    assert (method, numbers, len(salt), len(key)) == ("scrypt", ["16", "8", "1"], 32, 64)
    assert PASSWORD not in stored


def test_same_password_is_stored_differently_each_time() -> None:
    """Nobody can see that two people have chosen the same one."""
    hasher = PasswordHasher(LOW_COST)
    first, second = hasher.hash(PASSWORD), hasher.hash(PASSWORD)
    assert first.split("$")[4] != second.split("$")[4]
    assert first.split("$")[5] != second.split("$")[5]
    assert hasher.verify(PASSWORD, first)
    assert hasher.verify(PASSWORD, second)


@pytest.mark.parametrize(
    "password",
    ["", "correct horse batter", "correct horse battery ", "Correct horse battery", PASSWORD * 2],
)
def test_other_password_does_not_fit(password: str) -> None:
    """Capital letters and spaces count."""
    hasher = PasswordHasher(LOW_COST)
    assert not hasher.verify(password, hasher.hash(PASSWORD))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Jürgen", "Ju\N{COMBINING DIAERESIS}rgen"),
        ("a b", "a\N{NO-BREAK SPACE}b"),
        ("1a", "\N{FULLWIDTH DIGIT ONE}a"),
    ],
    ids=["two-part-letter", "other-space", "wide-digit"],
)
def test_same_password_fits_from_every_keyboard(first: str, second: str) -> None:
    """A Mac and a Windows computer can send different characters for the same key."""
    hasher = PasswordHasher(LOW_COST)
    assert first != second
    assert hasher.verify(second, hasher.hash(first))
    assert hasher.verify(first, hasher.hash(second))


def test_half_of_an_emoji_is_no_reason_to_fail() -> None:
    """A text field can give one, and it cannot be written as normal text."""
    hasher = PasswordHasher(LOW_COST)
    assert hasher.verify("half \ud83c", hasher.hash("half \ud83c"))
    assert not hasher.verify("half \ud83d", hasher.hash("half \ud83c"))


def test_known_answer_fits() -> None:
    """The third example of RFC 7914. Its key is longer, but begins with the same 32 bytes."""
    salt = b"SodiumChloride".hex()
    key = "7023bdcb3afd7348461c06cd81fd38ebfda8fbba904f8e3ea9b543f6545da1f2"
    stored = f"scrypt$16384$8$1${salt}${key}"
    assert PasswordHasher(LOW_COST).verify("pleaseletmein", stored)
    assert not PasswordHasher(LOW_COST).verify("pleaseletmeout", stored)


@pytest.mark.parametrize(
    "stored",
    [
        "",
        PASSWORD,
        f"scrypt$2$8$1${SALT}$",
        f"scrypt$2$8$1$${KEY}",
        f"scrypt$2$8$1${SALT}${KEY[:-2]}",
        f"scrypt$2$8$1${SALT}${KEY}00",
        f"scrypt$2$8$1${SALT}${KEY}\n",
        f"scrypt$2$8$1${SALT}${KEY.upper()}",
        f"scrypt$2$8$1${SALT[:-1]}${KEY}",
        f"scrypt$2$8${SALT}${KEY}",
        f"argon2$2$8$1${SALT}${KEY}",
        f"scrypt$-2$8$1${SALT}${KEY}",
        f"scrypt$3$8$1${SALT}${KEY}",
        f"scrypt$0$8$1${SALT}${KEY}",
        f"scrypt$2$0$1${SALT}${KEY}",
        f"scrypt$2$8$0${SALT}${KEY}",
        # More than 1 GB, and far more than any computer has.
        f"scrypt$1048576$8$1${SALT}${KEY}",
        f"scrypt$536870912$999$1${SALT}${KEY}",
    ],
)
def test_damaged_text_is_reported(stored: str) -> None:
    """It never counts as a match, and the error does not repeat it."""
    with pytest.raises(StorageError) as raised:
        PasswordHasher(LOW_COST).verify(PASSWORD, stored)
    message = "Lumara cannot read a password in its database, because it is damaged."
    assert str(raised.value) == message
    shown = "".join(traceback.format_exception(raised.value))
    assert KEY[:-2] not in shown
    assert PASSWORD not in shown


def test_text_with_less_work_needs_an_update() -> None:
    """A stronger one from a newer version stays as it is."""
    earlier, now, later = (PasswordHasher(cost).hash(PASSWORD) for cost in (8, 16, 32))
    hasher = PasswordHasher(16)
    assert [hasher.needs_update(text) for text in (earlier, now, later)] == [True, False, False]
    # Less memory, but the same work because of the third number.
    assert hasher.needs_update(f"scrypt$8$8$2${SALT}${KEY}") is False
    with pytest.raises(StorageError):
        hasher.needs_update("no hash")


def test_decoy_takes_as_long_as_a_real_password(calculations: list[dict[str, Any]]) -> None:
    """Only the time could tell whether a username exists."""
    hasher = PasswordHasher(16)
    real, decoy = hasher.hash(PASSWORD), hasher.decoy()
    calculations.clear()
    assert hasher.verify("wrong", real) is hasher.verify("wrong", decoy) is False
    first, second = calculations
    assert {**first, "salt": None} == {**second, "salt": None}
    assert len(first["salt"]) == len(second["salt"])
    assert hasher.decoy() != decoy


# --- New passwords -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "password",
    [
        PASSWORD,
        "abcdeabcdeab",
        "abcde" + " " * 7,
        "xxxxxxxx1234",
        "Анна живёт дома",
        "jan is not the username",
    ],
)
def test_long_password_is_accepted(password: str) -> None:
    """There is no rule for digits, symbols, or capital letters."""
    check_new_password(password, "jane")


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("", "Use at least 12 characters, such as a few words in a row."),
        ("abcdefghijk", "Use at least 12 characters, such as a few words in a row."),
        # Twelve characters as typed, but eleven after both parts of the "ü" are put together.
        ("abcdefghiju\N{COMBINING DIAERESIS}", "Use at least 12 characters, such as a few words "),
        ("abcde" + "x" * 196, "A password can have at most 200 characters."),
        ("aaaaaaaaaaaaaaaa", "Use at least 5 different characters."),
        ("123412341234", "Use at least 5 different characters."),
        (" " * 20, "Use at least 5 different characters."),
        ("I am jane and happy", "The password must not contain the username."),
        ("I am JANE and happy", "The password must not contain the username."),
    ],
)
def test_easy_password_is_refused(password: str, message: str) -> None:
    """The message says what to change, and does not repeat the password."""
    with pytest.raises(InputError) as raised:
        check_new_password(password, "jane")
    assert raised.value.field == "password"
    assert str(raised.value).startswith(message)
    assert not password.strip() or password not in str(raised.value)


def test_limits_of_the_length() -> None:
    """Both limits themselves are allowed."""
    assert (MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH) == (12, 200)
    check_new_password("abcdefghijkl", "jane")
    check_new_password("abcde" + "x" * 195, "jane")


@pytest.mark.parametrize("username", ["ed", "red"])
def test_short_username_may_be_part_of_the_password(username: str) -> None:
    """Somebody called Ed could otherwise not use many normal words."""
    check_new_password("a red bed is wedged", username)


def test_username_with_special_letters_is_found() -> None:
    """Usernames are stored in another spelling than the password is typed in."""
    with pytest.raises(InputError, match="must not contain the username"):
        check_new_password("Meine STRAẞE ist lang", "strasse")
