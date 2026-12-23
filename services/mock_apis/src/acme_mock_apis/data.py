"""Reads the vendors database, which stands in for each company's own."""

import os
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any, Protocol

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

Row = dict[str, Any]


class Data(Protocol):
    def rows(self, query: str, values: Mapping[str, Any]) -> list[Row]: ...


class Database:
    def __init__(self) -> None:
        self._pool = ConnectionPool(
            kwargs={
                "host": os.environ.get("SOURCE_DBS_HOST", "127.0.0.1"),
                "port": os.environ.get("SOURCE_DBS_PORT", "5433"),
                "dbname": "vendors",
                "user": "vendors_reader",
                "password": os.environ["VENDORS_READER_PASSWORD"],
                "autocommit": True,
                "options": "-c default_transaction_read_only=on -c timezone=UTC",
            },
            min_size=1,
            max_size=4,
            open=True,
        )

    def rows(self, query: str, values: Mapping[str, Any]) -> list[Row]:
        with self._pool.connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                rows = cursor.execute(query, values).fetchall()
        # As text, like real purchasing systems, because JSON numbers can't hold money exactly.
        return [
            {name: str(v) if isinstance(v, Decimal) else v for name, v in row.items()}
            for row in rows
        ]


def nest(parents: Sequence[Row], children: Sequence[Row], key: str, name: str) -> None:
    """Put each parent's children inside it, as a list."""
    found: dict[Any, list[Row]] = {parent[key]: [] for parent in parents}
    for child in children:
        found[child[key]].append(child)
    for parent in parents:
        parent[name] = found[parent[key]]
