"""Checks a temporary copy of the source databases. Run with "make test-sources"."""

import os
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from acme_simulator import settings
from acme_simulator.changes import TABLES
from acme_simulator.history import create_history, final_rows
from acme_simulator.live import Live
from psycopg import sql
from psycopg.errors import InsufficientPrivilege

DATABASES = ("booking", "pms", "vendors", "truth")
EVERY_TABLE = """
    SELECT format('%I.%I', schemaname, relname), relid FROM pg_stat_user_tables
    WHERE schemaname <> 'simulator' ORDER BY 1
"""


def connect(database: str, login: str) -> psycopg.Connection[Any]:
    name = "ADMIN" if login == "postgres" else login.upper()
    return psycopg.connect(
        host="127.0.0.1",
        port=os.environ["SOURCE_DBS_PORT"],
        dbname=database,
        user=login,
        password=os.environ[f"{name}_PASSWORD"],
        autocommit=True,
    )


def add_account(connection: psycopg.Connection[Any]) -> str:
    account = str(uuid4())
    connection.execute(
        "INSERT INTO accounts (account_id, email) VALUES (%s, 'not an email')", [account]
    )
    return account


@pytest.mark.parametrize("database", DATABASES)
def test_readers_can_read_everything_and_change_nothing(database: str) -> None:
    with connect(database, f"{database}_reader") as reader:
        tables = [name for name, _ in reader.execute(EVERY_TABLE)]
        assert tables
        for table in tables:
            reader.execute(f"SELECT * FROM {table} LIMIT 1")
            with pytest.raises(InsufficientPrivilege):
                reader.execute(f"DELETE FROM {table}")


@pytest.mark.parametrize("login", [*(f"{name}_reader" for name in DATABASES), "booking_cdc"])
def test_logins_cannot_open_other_databases(login: str) -> None:
    for database in DATABASES:
        if login.startswith(database):
            connect(database, login).close()
        else:
            with pytest.raises(psycopg.OperationalError, match="permission denied"):
                connect(database, login)


@pytest.mark.parametrize("database", DATABASES)
def test_every_table_tracks_changes(database: str) -> None:
    with connect(database, "postgres") as admin:
        for name, table_id in admin.execute(EVERY_TABLE).fetchall():
            triggers = admin.execute(
                "SELECT count(*) FROM pg_trigger WHERE tgrelid = %s AND tgname = 'set_updated_at'",
                [table_id],
            ).fetchone()
            indexes = admin.execute(
                "SELECT count(*) FROM pg_index WHERE indrelid = %s"
                " AND pg_get_indexdef(indexrelid) LIKE '%%(updated_at)'",
                [table_id],
            ).fetchone()
            assert triggers == (1,), f"{name} does not update updated_at"
            assert indexes == (1,), f"{name} is slow to search by updated_at"


def test_updated_at_moves_by_itself() -> None:
    with connect("booking", "simulator") as simulator:
        account = add_account(simulator)
        simulator.execute("UPDATE accounts SET phone = '1' WHERE account_id = %s", [account])
        row = simulator.execute(
            "SELECT updated_at > created_at FROM accounts WHERE account_id = %s", [account]
        ).fetchone()
        simulator.execute("DELETE FROM accounts WHERE account_id = %s", [account])
        assert row == (True,)


def test_every_booking_table_is_followed() -> None:
    with connect("booking", "postgres") as admin:
        followed = admin.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_publication_tables"
            " WHERE pubname = 'booking_changes' ORDER BY 1"
        ).fetchall()
        assert followed == [(name,) for name, _ in admin.execute(EVERY_TABLE)]


def test_deleted_row_reaches_the_change_log() -> None:
    """Change data capture must see what a deleted row held, not only that it went."""
    with connect("booking", "booking_cdc") as cdc, connect("booking", "simulator") as simulator:
        cdc.execute("SELECT pg_create_logical_replication_slot('test', 'test_decoding')")
        try:
            account = add_account(simulator)
            simulator.execute("DELETE FROM accounts WHERE account_id = %s", [account])
            changes = [
                text
                for (text,) in cdc.execute(
                    "SELECT data FROM pg_logical_slot_get_changes('test', NULL, NULL)"
                )
            ]
        finally:
            cdc.execute("SELECT pg_drop_replication_slot('test')")
    deleted = next(change for change in changes if "DELETE" in change)
    assert account in deleted
    assert "not an email" in deleted


def test_simulator_fills_every_database_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MAX_LEAD_DAYS", 10)
    until = datetime(2025, 1, 5, tzinfo=UTC)
    create_history(until)
    for database, tables in TABLES.items():
        with connect(database, f"{database}_reader") as reader:
            for table in tables:
                row = reader.execute(
                    sql.SQL("SELECT count(*), max(updated_at) < %s FROM {}").format(
                        sql.Identifier(table.name)
                    ),
                    [until],
                ).fetchone()
                assert row is not None
                assert row[0] > 0, f"{table.name} is empty"
                assert row[1], f"{table.name} has a change from the future"
    with pytest.raises(ValueError, match="already has a history"):
        create_history(until)


def test_live_run_carries_on_from_the_history(monkeypatch: pytest.MonkeyPatch) -> None:
    """Needs the history from the test above. Stops and starts again halfway."""
    monkeypatch.setattr(settings, "MAX_LEAD_DAYS", 10)
    middle, end = datetime(2025, 1, 6, 9, 30, tzinfo=UTC), datetime(2025, 1, 8, 12, tzinfo=UTC)
    for until in (middle, end):
        with Live() as live:
            live.catch_up(until)
    expected = final_rows(end)
    for database, tables in TABLES.items():
        with connect(database, f"{database}_reader") as reader:
            for table in tables:
                rows = expected.rows[database, table.name]
                columns = [name for name in next(iter(rows.values())) if name != "updated_at"]
                saved = reader.execute(
                    sql.SQL("SELECT {} FROM {}").format(
                        sql.SQL(", ").join(map(sql.Identifier, columns)),
                        sql.Identifier(table.name),
                    )
                ).fetchall()
                wanted = {tuple(row[column] for column in columns) for row in rows.values()}
                assert set(saved) == wanted, table.name
                assert len(saved) == len(wanted), table.name
