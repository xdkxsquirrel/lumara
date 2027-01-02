"""Checks the rules for usernames and names, and that two users never share a username."""

from __future__ import annotations

import traceback
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from fakes import FixedClock
from lumara.adapters.database.connection import Database
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.database.tables import RECORD_TABLES
from lumara.adapters.database.upgrades import UPGRADES, upgrade_database
from lumara.engine.input_errors import InputError
from lumara.engine.models.users import (
    MAX_FULL_NAME_LENGTH,
    MAX_USERNAME_LENGTH,
    Role,
    User,
    check_full_name,
    check_username,
)
from lumara.engine.records import StorageError

HASH = "a-made-up-hash"
# Every alphabet of Unicode is below this number. Only Chinese characters come after it.
END_OF_ALPHABETS = 0x20000
JANE = User("jane", "Jane Example", Role.ADMINISTRATOR, HASH, False, True)


@pytest.fixture(name="storage")
def storage_fixture(tmp_path: Path) -> Iterator[SqlStorage]:
    """Yield a new database with Lumara's own tables."""
    path = tmp_path / "lumara.db"
    upgrade_database(path, UPGRADES, FixedClock())
    with closing(SqlStorage(Database(path), RECORD_TABLES, FixedClock())) as storage:
        yield storage


def refused(check: Callable[[str], str], text: str) -> InputError:
    """Return the error for a text, which must not repeat it."""
    with pytest.raises(InputError) as raised:
        check(text)
    # A space or a single symbol can also be part of the explanation.
    assert len(text.strip()) < 2 or text not in "".join(traceback.format_exception(raised.value))
    return raised.value


# --- Usernames -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "username"),
    [
        ("jane", "jane"),
        ("JANE", "jane"),
        ("  Jane\t\n", "jane"),
        ("\N{NO-BREAK SPACE}Jane", "jane"),
        ("Jane.Example-1_b@example.com", "jane.example-1_b@example.com"),
        ("Jürgen", "jürgen"),
        ("Ju\N{COMBINING DIAERESIS}rgen", "jürgen"),
        ("STRASSE", "strasse"),
        ("Straße", "strasse"),
        ("\N{FULLWIDTH LATIN CAPITAL LETTER J}ane", "jane"),
        ("प्रिया", "प्रिया"),
        ("Анна", "анна"),
        ("7", "7"),
    ],
)
def test_username_has_one_spelling(text: str, username: str) -> None:
    """The same person can sign in with any keyboard, and with Caps Lock on."""
    assert check_username(text) == username


@pytest.mark.parametrize(
    "text",
    [
        "jane example",
        "jane/example",
        "jane\\example",
        "jane,example",
        "jane\nexample",
        "jane\x00",
        "jane\N{ZERO WIDTH SPACE}",
        "jane\N{CACTUS}",
        "jane'; DROP TABLE users; --",
        "jane\ud83c",
    ],
    ids=ascii,
)
def test_other_characters_are_refused(text: str) -> None:
    """An invisible character would make two different users look the same."""
    error = refused(check_username, text)
    assert error.field == "username"
    assert str(error) == "A username can have only letters, digits, and . - _ @, but no spaces."


@pytest.mark.parametrize("text", ["", "   ", "\t\n"], ids=ascii)
def test_empty_username_is_refused(text: str) -> None:
    """The message says what to do instead of naming a rule."""
    error = refused(check_username, text)
    assert (error.field, str(error)) == ("username", "Enter a username.")


def test_length_of_a_username_has_a_limit() -> None:
    """Only the text that is stored counts."""
    assert MAX_USERNAME_LENGTH == 50
    assert check_username("a" * 50) == "a" * 50
    assert check_username(" " * 30 + "a" * 50 + " ") == "a" * 50
    # Each of these letters is stored as "ss".
    assert check_username("ß" * 25) == "s" * 50
    for text in ("a" * 51, "ß" * 26):
        error = refused(check_username, text)
        assert error.field == "username"
        assert str(error) == "A username can have at most 50 characters."


def test_checked_username_never_changes_again() -> None:
    """Otherwise, a user could be saved once and then never be found."""
    # An accent after a letter is what makes the order of the steps matter.
    for code in range(END_OF_ALPHABETS):
        for text in (chr(code), f"{chr(code)}\N{COMBINING ACUTE ACCENT}"):
            try:
                username = check_username(text)
            except InputError:
                continue
            assert check_username(username) == username, ascii(text)


# --- Full names ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "full_name"),
    [
        ("Jane Example", "Jane Example"),
        ("  Jane   van  der Example ", "Jane van der Example"),
        ("Jane\tExample\r\n", "Jane Example"),
        ("Jane\N{NO-BREAK SPACE}\N{IDEOGRAPHIC SPACE}Example", "Jane Example"),
        ("Zoe\N{COMBINING DIAERESIS} O'Brien-Smith, Jr. 🌵", "Zoë O'Brien-Smith, Jr. 🌵"),
        ("X", "X"),
    ],
)
def test_full_name_loses_only_needless_spaces(text: str, full_name: str) -> None:
    """Names have no other rules, because people have every kind of name."""
    assert check_full_name(text) == full_name
    assert check_full_name(full_name) == full_name


@pytest.mark.parametrize("character", ["\x00", "\x07", "\x1b", "\x7f", "\x9f", "\ud83c"], ids=ascii)
def test_character_that_cannot_be_shown_is_refused(character: str) -> None:
    """The last one is half of an emoji, which the database could not store."""
    error = refused(check_full_name, f"Jane{character} Example")
    assert error.field == "full_name"
    assert str(error) == "This name has a character that cannot be shown. Type the name again."


@pytest.mark.parametrize("text", ["", "   ", "\t\n"], ids=ascii)
def test_empty_full_name_is_refused(text: str) -> None:
    """A list of users would have an empty line."""
    error = refused(check_full_name, text)
    assert (error.field, str(error)) == ("full_name", "Enter a full name.")


def test_length_of_a_full_name_has_a_limit() -> None:
    """Only the text that is stored counts."""
    assert MAX_FULL_NAME_LENGTH == 100
    name = "J" * 49 + " " + "E" * 50
    assert check_full_name(name.replace(" ", "     ")) == name
    error = refused(check_full_name, name + "E")
    assert error.field == "full_name"
    assert str(error) == "A full name can have at most 100 characters."


# --- The record ----------------------------------------------------------------------------


def test_hash_is_never_shown() -> None:
    """A user can end up in an error message or in a log."""
    for shown in (repr(JANE), str(JANE), f"{JANE}", repr([JANE])):
        assert "Jane Example" in shown
        assert HASH not in shown


def test_user_is_changed_by_copying() -> None:
    """A screen can still show the user as it was."""
    with pytest.raises(FrozenInstanceError):
        JANE.is_active = False
    assert replace(JANE, is_active=False).is_active is False
    assert JANE.is_active is True


def test_stored_roles_never_change() -> None:
    """Databases out there contain these texts, and a user with another one cannot be loaded."""
    assert {role.name: role.value for role in Role} == {
        "ADMINISTRATOR": "administrator",
        "STAFF": "staff",
    }


@pytest.mark.parametrize("username", ["Jane", " jane", "Ju\N{COMBINING DIAERESIS}rgen"], ids=ascii)
def test_username_in_another_spelling_is_a_mistake(username: str) -> None:
    """A service that forgets to check it could create the same user twice."""
    with pytest.raises(ValueError, match="as check_username returns it") as raised:
        replace(JANE, username=username)
    assert username not in str(raised.value)


# --- The table -----------------------------------------------------------------------------


@pytest.mark.parametrize("role", Role)
@pytest.mark.parametrize("flag", [True, False])
def test_user_is_loaded_as_saved(role: Role, flag: bool, storage: SqlStorage) -> None:
    """The hash is saved too, although it is never shown."""
    user = User(check_username("Zoë"), "Zoë 🌵", role, HASH, flag, not flag)
    with storage.write() as work:
        added = work.add(user)
    with storage.read() as view:
        assert view.get(User, added.id).value == user
        assert view.find(User, username="zoë", role=role, is_active=not flag) == [added]
        assert view.get(User, added.id).value.password_hash == HASH


@pytest.mark.parametrize("text", ["jane", "JANE", " Jane "])
def test_username_exists_only_once(text: str, storage: SqlStorage) -> None:
    """The database refuses a second one, even if two windows add it at the same moment."""
    with storage.write() as work:
        added = work.add(replace(JANE, is_active=False))
    other = replace(JANE, username=check_username(text), full_name="Someone Else")
    with pytest.raises(StorageError) as raised, storage.write() as work:
        work.add(other)
    shown = "".join(traceback.format_exception(raised.value))
    assert HASH not in shown
    assert "Someone Else" not in shown
    with storage.read() as view:
        assert view.find(User) == [added]


def test_user_cannot_take_the_username_of_another(storage: SqlStorage) -> None:
    """Changing a user is refused like adding one."""
    with storage.write() as work:
        jane = work.add(JANE)
        sam = work.add(replace(JANE, username="sam"))
    with pytest.raises(StorageError), storage.write() as work:
        work.save(replace(sam, value=replace(sam.value, username="jane")))
    with storage.read() as view:
        assert [view.get(User, user.id) for user in (jane, sam)] == [jane, sam]
