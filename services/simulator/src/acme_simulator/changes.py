"""Changes to database rows, and how to save them."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Literal, NamedTuple, Protocol

import psycopg
from psycopg import sql

from acme_simulator.world import Event

Key = tuple[Any, ...]
Row = dict[str, Any]


class Table(NamedTuple):
    name: str
    key: tuple[str, ...]


# Every table each database's writers fill. A table comes after the ones it refers to.
TABLES = {
    "booking": (
        Table("accounts", ("account_id",)),
        Table("bookings", ("booking_id",)),
        Table("booking_lines", ("booking_line_id",)),
        Table("payments", ("payment_id",)),
    ),
    "pms": (
        Table("guests", ("guest_no",)),
        Table("stays", ("stay_no",)),
        Table("room_assignments", ("assignment_no",)),
        Table("folios", ("folio_no",)),
        Table("folio_charges", ("charge_no",)),
        Table("business_dates", ("hotel_code",)),
    ),
    "vendors": (
        Table("procurement.suppliers", ("supplier_code",)),
        Table("procurement.purchase_orders", ("order_id",)),
        Table("procurement.purchase_order_lines", ("order_line_id",)),
        Table("procurement.deliveries", ("delivery_id",)),
        Table("procurement.invoices", ("invoice_id",)),
        Table("procurement.invoice_lines", ("invoice_line_id",)),
        Table("workforce.employees", ("employee_id",)),
        Table("workforce.pay_rates", ("employee_id", "valid_from")),
        Table("workforce.shifts", ("shift_id",)),
        Table("workforce.clock_ins", ("clock_in_id",)),
        Table("loyalty.members", ("member_no",)),
        Table("loyalty.points", ("points_id",)),
    ),
    "truth": (
        Table("people", ("person_id",)),
        Table("person_records", ("source_system", "source_id")),
    ),
}


class Change(NamedTuple):
    database: str
    table: str
    action: Literal["insert", "update", "delete"]
    key: Key
    values: Row


def identifier(table: str) -> sql.Identifier:
    """A table's name for SQL. Some names have a schema in front, such as loyalty.points."""
    return sql.Identifier(*table.split("."))


class Writer(Protocol):
    """Turns what happened into one system's own records."""

    def write(self, when: datetime, event: Event) -> Iterable[Change]: ...


class FinalRows:
    """Works out how the tables look after many changes, without a database.

    Two years of changes would take far longer to replay one at a time.
    """

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[Key, Row]] = {
            (database, table.name): {} for database, tables in TABLES.items() for table in tables
        }

    def apply(self, when: datetime, change: Change) -> None:
        rows = self.rows[change.database, change.table]
        if change.action == "insert":
            if change.key in rows:
                raise ValueError(f"{change.table} already has {change.key}")
            rows[change.key] = {**change.values, "updated_at": when}
            # The business dates table has no created_at.
            if change.table != "business_dates":
                rows[change.key]["created_at"] = when
        elif change.action == "update":
            rows[change.key].update(change.values, updated_at=when)
        else:
            del rows[change.key]


def save_change(cursor: psycopg.Cursor[Any], when: datetime, change: Change) -> None:
    """Make one change in a real database.

    created_at says when it happened. The database sets updated_at to the real time, even
    when catching up on the past. Otherwise a pipeline that has already read that hour
    would never see the change.
    """
    table = identifier(change.table)
    if change.action == "insert":
        values = dict(change.values)
        if change.table != "business_dates":
            values["created_at"] = when
        command = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            table,
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join([sql.Placeholder()] * len(values)),
        )
        cursor.execute(command, list(values.values()))
        return
    names = next(t.key for t in TABLES[change.database] if t.name == change.table)
    where = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(n)) for n in names)
    if change.action == "update":
        updates = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(column)) for column in change.values
        )
        command = sql.SQL("UPDATE {} SET {} WHERE {}").format(table, updates, where)
        cursor.execute(command, [*change.values.values(), *change.key])
    else:
        cursor.execute(sql.SQL("DELETE FROM {} WHERE {}").format(table, where), change.key)
    if cursor.rowcount != 1:
        raise ValueError(f"{change.table} has no row {change.key}, so it can't be changed")


def save_history(
    connection: psycopg.Connection[Any],
    database: str,
    rows: Mapping[tuple[str, str], Mapping[Key, Row]],
    until: datetime,
) -> dict[str, int]:
    """Fill one empty database, all or nothing. Returns the number of rows in each table."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO simulator.progress VALUES ('history', %s) ON CONFLICT DO NOTHING", [until]
        )
        if cursor.rowcount == 0:
            raise ValueError(f"{database} already has a history")
        saved = {}
        for table in TABLES[database]:
            records = rows[database, table.name]
            saved[table.name] = len(records)
            if not records:
                continue
            columns = list(next(iter(records.values())))
            command = sql.SQL("COPY {} ({}) FROM STDIN").format(
                identifier(table.name), sql.SQL(", ").join(map(sql.Identifier, columns))
            )
            with cursor.copy(command) as copy:
                for record in records.values():
                    copy.write_row([record[column] for column in columns])
    connection.execute("ANALYZE")
    return saved
