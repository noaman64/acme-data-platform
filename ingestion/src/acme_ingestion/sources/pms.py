"""The front desk's system (the PMS): a Postgres database we may only read.

Copies rows that changed in a window, using each row's updated_at. That can't see rows
that were really deleted, so a separate job lists every ID that still exists.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import psycopg
import pyarrow as pa
from psycopg import sql

from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.windows import Window

log = logging.getLogger(__name__)

SOURCE = "pms"
# Each table and its ID column.
TABLES = {
    "guests": "guest_no",
    "stays": "stay_no",
    "room_assignments": "assignment_no",
    "folios": "folio_no",
    "folio_charges": "charge_no",
    "business_dates": "hotel_code",
}
# Hotels are never deleted, so their dates don't need a list of IDs.
KEY_TABLES = [table for table in TABLES if table != "business_dates"]

# A row gets its updated_at when its transaction starts, but we can only see it once the
# transaction ends. Reading a little of the previous window again catches the late ones.
OVERLAP = timedelta(minutes=15)

# Postgres types and how to store them. Text is by far the most common.
ARROW_TYPES: dict[str, pa.DataType] = {
    "bool": pa.bool_(),
    "int4": pa.int32(),
    "int8": pa.int64(),
    "text": pa.string(),
    "bpchar": pa.string(),
    "date": pa.date32(),
    "timestamptz": pa.timestamp("us", tz="UTC"),
}


def key_list(table: str) -> str:
    """The name that a table's list of IDs is saved under."""
    return f"{table}_keys"


def extract_changes(
    connection: psycopg.Connection[Any], writer: RawWriter, window: Window, run_id: str
) -> list[Manifest]:
    """Copy the rows of every table that changed in the window."""
    manifests = []
    with one_moment(connection):
        for table in TABLES:
            query = sql.SQL("SELECT * FROM {} WHERE updated_at >= %s AND updated_at < %s").format(
                sql.Identifier(table)
            )
            rows = read_table(connection, query, [window.start - OVERLAP, window.end])
            manifests.append(writer.write_table(SOURCE, table, window, run_id, rows))
    return manifests


def extract_keys(
    connection: psycopg.Connection[Any], writer: RawWriter, window: Window, run_id: str
) -> list[Manifest]:
    """List every ID that exists now. The window only says which week the list is for."""
    manifests = []
    with one_moment(connection):
        for table in KEY_TABLES:
            query = sql.SQL("SELECT {} FROM {}").format(
                sql.Identifier(TABLES[table]), sql.Identifier(table)
            )
            rows = read_table(connection, query, [])
            manifests.append(writer.write_table(SOURCE, key_list(table), window, run_id, rows))
    return manifests


@contextmanager
def one_moment(connection: psycopg.Connection[Any]) -> Iterator[None]:
    """Make every query see the database as it was at the same instant.

    Otherwise a bill could be copied without a charge that arrived between two queries.
    """
    connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    connection.read_only = True
    with connection.transaction():
        yield


def read_table(
    connection: psycopg.Connection[Any], query: sql.Composed, values: list[Any]
) -> pa.Table:
    """Read a query's rows, keeping the exact types that the database uses."""
    with connection.cursor() as cursor:
        cursor.execute(query, values)
        fields = [pa.field(c.name, arrow_type(connection, c)) for c in cursor.description or []]
        rows = cursor.fetchall()
    columns = list(zip(*rows, strict=True)) or [()] * len(fields)
    arrays = [pa.array(c, type=f.type) for c, f in zip(columns, fields, strict=True)]
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields))


def arrow_type(connection: psycopg.Connection[Any], column: psycopg.Column) -> pa.DataType:
    info = connection.adapters.types.get(column.type_code)
    name = info.name if info else str(column.type_code)
    if name == "numeric" and column.precision:
        # An exact decimal, because floating-point numbers can't hold money exactly.
        return pa.decimal128(column.precision, column.scale or 0)
    if name not in ARROW_TYPES:
        raise ValueError(f"Column {column.name} has a type we don't handle yet: {name}")
    return ARROW_TYPES[name]
