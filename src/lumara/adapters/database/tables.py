"""All tables of Lumara, and the business record that each one stores.

A change here also needs an upgrade step for databases that already exist.
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import MetaData, Table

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

# The dataclass of each business record, and its table.
RECORD_TABLES: Mapping[type, Table] = {}
