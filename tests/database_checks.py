"""Checks that every table follows the layout that storage and a remote database rely on."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import fields

from sqlalchemy import Integer, MetaData, Table, Text

from lumara.adapters.database.columns import UtcTimestamp, UuidText

# Written down a second time on purpose, so that a change to `record_table` is noticed.
STANDARD_COLUMNS = {
    "id": UuidText,
    "created_at": UtcTimestamp,
    "updated_at": UtcTimestamp,
    "row_version": Integer,
}
# Types that SQLite accepts in a strict table and that read back exactly as saved.
ALLOWED_TYPES = (UuidText, UtcTimestamp, Text, Integer)


def find_table_problems(metadata: MetaData, record_tables: Mapping[type, Table]) -> list[str]:
    """Return one line for each way in which the tables break the rules.

    Args:
        metadata: The collection that holds every table.
        record_tables: The dataclass of each business record, and its table.
    """
    problems: list[str] = []
    with_record = list(record_tables.values())
    for table in metadata.tables.values():
        found = [*column_problems(table), *rule_problems(table)]
        problems += [f"{table.name}: {problem}" for problem in found]
        if table not in with_record:
            problems.append(f"{table.name}: no dataclass")
    for kind, table in record_tables.items():
        problems += [f"{kind.__name__}: {problem}" for problem in field_problems(kind, table)]
        if table not in metadata.tables.values():
            problems.append(f"{kind.__name__}: table {table.name} is not in the metadata")
    return sorted(problems)


def column_problems(table: Table) -> Iterator[str]:
    """Yield missing standard columns, and columns that are defined in another way."""
    for name, column_type in STANDARD_COLUMNS.items():
        column = table.columns.get(name)
        if column is None:
            yield f"no column {name}"
        elif type(column.type) is not column_type or column.nullable:
            yield f"column {name} must be a required {column_type.__name__}"
    for column in table.columns:
        # A subclass can have another name in the database, so only the exact type counts.
        if type(column.type) not in ALLOWED_TYPES:
            yield f"column {column.name} has the type {type(column.type).__name__}"


def rule_problems(table: Table) -> Iterator[str]:
    """Yield missing rules, and rules that an upgrade could not refer to."""
    if not table.dialect_options["sqlite"]["strict"]:
        yield "not STRICT"
    rules = {*table.constraints, *table.indexes}
    if [column.name for column in table.primary_key] != ["id"]:
        yield "the key is not id"
        # SQLAlchemy gives a table without a key an empty one that never reaches the database.
        rules -= {table.primary_key}
    for rule in rules:
        if rule.name is None:
            yield f"{type(rule).__name__} without a name"
    if f"ck_{table.name}_row_version" not in {rule.name for rule in rules}:
        yield "no lowest row_version"


def field_problems(kind: type, table: Table) -> Iterator[str]:
    """Yield where the fields of a dataclass and the columns of its table differ."""
    names = {field.name for field in fields(kind)}
    columns = set(table.columns.keys()) - STANDARD_COLUMNS.keys()
    for name in names - columns:
        yield f"field {name} has no column"
    for name in columns - names:
        yield f"column {name} has no field"
