"""Checks that every table follows the layout that storage and a remote database rely on.

It also compares the tables with the result of the upgrades.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import fields
from pathlib import Path

from sqlalchemy import Connection, Inspector, Integer, MetaData, Table, Text, inspect

from fakes import FixedClock
from lumara.adapters.database.columns import ChoiceText, UtcTimestamp, UuidText, YesNo
from lumara.adapters.database.connection import Database
from lumara.adapters.database.upgrades import FINISHED_UPGRADES, Upgrade, upgrade_database

# Written down a second time on purpose, so that a change to `record_table` is noticed.
STANDARD_COLUMNS = {
    "id": UuidText,
    "created_at": UtcTimestamp,
    "updated_at": UtcTimestamp,
    "row_version": Integer,
}
# Types that SQLite accepts in a strict table and that read back exactly as saved.
ALLOWED_TYPES = (UuidText, UtcTimestamp, ChoiceText, YesNo, Text, Integer)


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


def find_schema_differences(metadata: MetaData, upgrades: Sequence[Upgrade]) -> list[str]:
    """Return where a new database from the tables differs from an upgraded one.

    Args:
        metadata: The collection that holds the newest definition of every table.
        upgrades: All upgrades, which should lead to the same tables.
    """
    with tempfile.TemporaryDirectory() as folder:
        upgraded, defined = Path(folder) / "upgraded.db", Path(folder) / "defined.db"
        upgrade_database(upgraded, upgrades, FixedClock())
        with closing(Database(defined)) as database, database.write() as connection:
            metadata.create_all(connection)
        in_upgrades, in_tables = describe_schema(upgraded), describe_schema(defined)
    return sorted(
        [f"only in the upgrades: {line}" for line in in_upgrades - in_tables]
        + [f"only in the tables: {line}" for line in in_tables - in_upgrades]
    )


def describe_schema(path: Path) -> set[str]:
    """Return one line for each column and rule in a database.

    The order of the columns is left out, because an upgrade can add one only at the end. Default
    values are left out too, because an upgrade needs one to add a required column.
    """
    lines: set[str] = set()
    with closing(Database(path)) as database, database.read() as connection:
        inspector = inspect(connection)
        for table in set(inspector.get_table_names()) - {FINISHED_UPGRADES.name}:
            found = [*describe_columns(inspector, table), *describe_rules(inspector, table)]
            if is_strict(connection, table):
                found.append("strict")
            lines |= {f"{table}: {line}" for line in found}
    return lines


def describe_columns(inspector: Inspector, table: str) -> Iterator[str]:
    """Yield a line for each column, for the key, and for each link."""
    for column in inspector.get_columns(table):
        use = "optional" if column["nullable"] else "required"
        yield f"column {column['name']} {column['type']} {use}"
    key = inspector.get_pk_constraint(table)
    yield f"key {key['name']} ({', '.join(key['constrained_columns'])})"
    for link in inspector.get_foreign_keys(table):
        source = f"{link['name']} ({', '.join(link['constrained_columns'])})"
        target = f"{link['referred_table']} ({', '.join(link['referred_columns'])})"
        yield f"link {source} to {target} {link['options'].get('ondelete', 'NO ACTION')}"


def describe_rules(inspector: Inspector, table: str) -> Iterator[str]:
    """Yield a line for each unique value, checked rule, and index."""
    for unique in inspector.get_unique_constraints(table):
        yield f"unique {unique['name']} ({', '.join(unique['column_names'])})"
    for rule in inspector.get_check_constraints(table):
        yield f"rule {rule['name']} {' '.join(rule['sqltext'].split())}"
    for index in inspector.get_indexes(table):
        kind = "unique index" if index["unique"] else "index"
        yield f"{kind} {index['name']} ({', '.join(map(str, index['column_names']))})"


def is_strict(connection: Connection, table: str) -> bool:
    """Return whether SQLite checks the type of each value in a table."""
    statement = "SELECT strict FROM pragma_table_list WHERE name = ?"
    return bool(connection.exec_driver_sql(statement, (table,)).scalar_one())
