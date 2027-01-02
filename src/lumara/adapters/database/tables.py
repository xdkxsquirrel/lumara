"""All tables of Lumara, and the business record that each one stores.

A change here also needs an upgrade step for databases that already exist.
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import Column, MetaData, Table, Text

from lumara.adapters.database.columns import ChoiceText, YesNo, record_table
from lumara.engine.models.users import Role, User

# Gives every rule and index the same name in both databases, so that an upgrade can refer to it.
# Otherwise PostgreSQL would choose its own names, and SQLite would use none.
NAMING_RULE = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}

METADATA = MetaData(naming_convention=NAMING_RULE)

USERS = record_table(
    "users",
    METADATA,
    Column("username", Text, nullable=False, unique=True),
    Column("full_name", Text, nullable=False),
    Column("role", ChoiceText(Role), nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("must_change_password", YesNo, nullable=False),
    Column("is_active", YesNo, nullable=False),
)

# The dataclass of each business record, and its table.
RECORD_TABLES: Mapping[type, Table] = {User: USERS}
