"""Checks that Lumara's tables obey the rules, and that each broken rule is reported."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

import pytest
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    Uuid,
)

from database_checks import find_schema_differences, find_table_problems
from lumara.adapters.database.columns import (
    ChoiceText,
    UtcTimestamp,
    UuidText,
    YesNo,
    record_table,
)
from lumara.adapters.database.tables import METADATA, NAMING_RULE, RECORD_TABLES
from lumara.adapters.database.upgrades import UPGRADES


@dataclass(frozen=True)
class Note:
    """A made-up business record."""

    text: str


def new_metadata() -> MetaData:
    """Return an empty collection with Lumara's naming rule."""
    return MetaData(naming_convention=NAMING_RULE)


def problems_with(*columns: Column[Any]) -> list[str]:
    """Return the problems of a table for notes that has some extra columns."""
    metadata = new_metadata()
    table = record_table("note", metadata, Column("text", Text), *columns)
    return find_table_problems(metadata, {Note: table})


def problems_by_hand(
    change: Callable[[dict[str, Any]], object],
    naming: dict[str, str] = NAMING_RULE,
    strict: bool = True,
) -> list[str]:
    """Return the problems of a table that does not use `record_table`.

    Args:
        change: Gets the parts of a correct table by name, and may replace or remove some.
        naming: The naming rule.
        strict: Whether SQLite checks the types of stored values.
    """
    parts: dict[str, Any] = {
        "id": Column("id", UuidText, primary_key=True),
        "created_at": Column("created_at", UtcTimestamp, nullable=False),
        "updated_at": Column("updated_at", UtcTimestamp, nullable=False),
        "row_version": Column("row_version", Integer, nullable=False),
        "text": Column("text", Text),
        "rule": CheckConstraint("row_version >= 1", name="row_version"),
    }
    change(parts)
    metadata = MetaData(naming_convention=naming)
    table = Table("note", metadata, *parts.values(), sqlite_strict=strict)
    return find_table_problems(metadata, {Note: table})


def test_lumara_tables_obey_every_rule() -> None:
    """The real tables have no problems."""
    assert METADATA.naming_convention == NAMING_RULE
    assert find_table_problems(METADATA, RECORD_TABLES) == []


def test_lumara_upgrades_lead_to_its_tables() -> None:
    """A table that changes without an upgrade would be missing in existing databases."""
    assert find_schema_differences(METADATA, UPGRADES) == []


def test_correct_tables_are_accepted() -> None:
    """Links, unique values, and indexes get their names from the naming rule."""
    metadata = new_metadata()
    link = Column("text", UuidText, ForeignKey("other.id"), index=True, unique=False)
    other = record_table("other", metadata, Column("text", Text, unique=True))
    note = record_table("note", metadata, link)

    @dataclass(frozen=True)
    class Other:
        """A second made-up record."""

        text: str

    assert find_table_problems(metadata, {Note: note, Other: other}) == []
    assert problems_by_hand(lambda parts: None) == []


@pytest.mark.parametrize("name", ["created_at", "updated_at"])
def test_missing_standard_column_is_reported(name: str) -> None:
    """Storage fills these columns in every table."""
    assert problems_by_hand(lambda parts: parts.pop(name)) == [f"note: no column {name}"]


def test_missing_key_is_reported() -> None:
    """Without an ID, a record can never be found again."""
    expected = ["note: no column id", "note: the key is not id"]
    assert problems_by_hand(lambda parts: parts.pop("id")) == expected


def test_missing_version_is_reported() -> None:
    """Without a version, one person could overwrite the change of another."""

    def remove(parts: dict[str, Any]) -> None:
        """Remove the column and the rule that needs it."""
        del parts["row_version"], parts["rule"]

    expected = ["note: no column row_version", "note: no lowest row_version"]
    assert problems_by_hand(remove) == expected


@pytest.mark.parametrize(
    ("column", "problem"),
    [
        (Column("id", UuidText, nullable=False), "the key is not id"),
        (Column("id", Text, primary_key=True), "column id must be a required UuidText"),
        (Column("created_at", UtcTimestamp), "column created_at must be a required UtcTimestamp"),
        (Column("updated_at", Text, nullable=False), "column updated_at must be a required Utc"),
        (Column("row_version", Integer), "column row_version must be a required Integer"),
    ],
    ids=["id-not-key", "id-type", "optional-time", "time-type", "optional-version"],
)
def test_wrong_standard_column_is_reported(column: Column[Any], problem: str) -> None:
    """The name alone is not enough."""
    found = problems_by_hand(lambda parts: parts.update({column.name: column}))
    assert len(found) == 1
    assert found[0].startswith(f"note: {problem}")


class Size(Enum):
    """A made-up choice."""

    SMALL = "small"


@pytest.mark.parametrize(
    "column_type", [UuidText(), UtcTimestamp(), ChoiceText(Size), YesNo(), Integer()], ids=repr
)
def test_allowed_column_type_is_accepted(column_type: Any) -> None:
    """These are the types that read back exactly as saved."""
    assert problems_by_hand(lambda parts: parts.update(text=Column("text", column_type))) == []


@pytest.mark.parametrize(
    "column_type", [Boolean(), BigInteger(), DateTime(), Numeric(), String(50), Uuid()], ids=repr
)
def test_other_column_type_is_reported(column_type: Any) -> None:
    """SQLite refuses these types in a strict table, or they read back differently."""
    found = problems_by_hand(lambda parts: parts.update(text=Column("text", column_type)))
    assert found == [f"note: column text has the type {type(column_type).__name__}"]


def test_table_without_strict_is_reported() -> None:
    """SQLite would accept text in a number column."""
    assert problems_by_hand(lambda parts: None, strict=False) == ["note: not STRICT"]


def test_missing_version_rule_is_reported() -> None:
    """Version 0 would break the check for changes by someone else."""
    assert problems_by_hand(lambda parts: parts.pop("rule")) == ["note: no lowest row_version"]


def test_rule_without_a_name_is_reported() -> None:
    """An upgrade could not refer to it."""
    column = Column("text", Text, unique=True)
    only_checks = {"ck": NAMING_RULE["ck"]}

    def add_rules(parts: dict[str, Any]) -> None:
        """Ask for a unique value and for an index."""
        parts.update(text=column, index=Index(None, column))

    assert problems_by_hand(add_rules, naming=only_checks) == [
        "note: Index without a name",
        "note: PrimaryKeyConstraint without a name",
        "note: UniqueConstraint without a name",
    ]


def test_table_and_dataclass_must_belong_together() -> None:
    """Storage needs both, and finds the table through the dataclass."""
    metadata = new_metadata()
    table = record_table("note", metadata, Column("text", Text))
    assert find_table_problems(metadata, {}) == ["note: no dataclass"]
    expected = ["Note: table note is not in the metadata"]
    assert find_table_problems(new_metadata(), {Note: table}) == expected


def test_different_fields_and_columns_are_reported() -> None:
    """A field without a column would be lost when it is saved."""
    assert problems_with(Column("extra", Text)) == ["Note: column extra has no field"]
    expected = ["Note: column body has no field", "Note: field text has no column"]
    assert problems_by_hand(lambda parts: parts.update(text=Column("body", Text))) == expected
