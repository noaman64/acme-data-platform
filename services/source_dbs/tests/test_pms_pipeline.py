"""The front desk pipeline, from a real Postgres database to a warehouse in memory."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
import duckdb
import psycopg
import pytest
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.windows import Window
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources import pms
from moto import mock_aws
from psycopg import sql

from .conftest import connect

# Far enough ahead that nothing else in the tests falls inside it.
HOUR = datetime(2030, 1, 1, 9, tzinfo=UTC)
WINDOW = Window(HOUR, HOUR + timedelta(hours=1))
NEXT = Window(WINDOW.end, WINDOW.end + timedelta(hours=1))


class Pipeline:
    def __init__(self, simulator: psycopg.Connection[Any], db: duckdb.DuckDBPyConnection) -> None:
        self.simulator = simulator
        self.db = db
        s3 = boto3.client("s3", region_name="eu-west-2")
        s3.create_bucket(
            Bucket="lake", CreateBucketConfiguration={"LocationConstraint": "eu-west-2"}
        )
        self.writer = RawWriter(s3, "lake", code_version="test")
        self.loader = DuckDBLoader(db, "raw_test", s3, "lake")

    def add_guest(self, number: int, name: str, updated_at: datetime) -> None:
        self.simulator.execute(
            "INSERT INTO guests (guest_no, last_name, updated_at) VALUES (%s, %s, %s)",
            [number, name, updated_at],
        )

    def copy(self, window: Window, run_id: str = "run1", read: Any = pms.extract_changes) -> None:
        with connect("pms", "pms_reader") as reader:
            manifests: list[Manifest] = read(reader, self.writer, window, run_id)
        for manifest in manifests:
            self.loader.load_batch(manifest)
            self.loader.check_batch(manifest)

    def guests(self) -> list[Any]:
        return self.db.execute(
            "SELECT guest_no, last_name, _run_id FROM raw_test.pms.guests ORDER BY ALL"
        ).fetchall()


@pytest.fixture
def pipeline(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pipeline]:
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with (
        mock_aws(),
        connect("pms", "simulator") as simulator,
        duckdb.connect(":memory:") as db,
    ):
        db.execute("ATTACH ':memory:' AS raw_test")
        yield Pipeline(simulator, db)
        simulator.execute("DELETE FROM stays WHERE guest_no BETWEEN 1 AND 9")
        simulator.execute("DELETE FROM guests WHERE guest_no BETWEEN 1 AND 9")


def test_copies_only_the_window_and_a_little_before(pipeline: Pipeline) -> None:
    pipeline.add_guest(1, "Too early", HOUR - timedelta(minutes=16))
    pipeline.add_guest(2, "Overlap", HOUR - timedelta(minutes=15))
    pipeline.add_guest(3, "Inside", HOUR)
    pipeline.add_guest(4, "Too late", WINDOW.end)
    pipeline.copy(WINDOW)
    assert [name for _, name, _ in pipeline.guests()] == ["Overlap", "Inside"]


def test_running_an_hour_again_replaces_it(pipeline: Pipeline) -> None:
    pipeline.add_guest(1, "Smith", HOUR)
    for run_id in ("run1", "run2", "run3"):
        pipeline.copy(WINDOW, run_id)
    assert pipeline.guests() == [(1, "Smith", "run3")]


def test_a_row_saved_late_is_caught_next_time(pipeline: Pipeline) -> None:
    with connect("pms", "simulator") as slow, slow.transaction():
        slow.execute(
            "INSERT INTO guests (guest_no, last_name, updated_at) VALUES (1, 'Slow', %s)",
            [WINDOW.end - timedelta(minutes=5)],
        )
        pipeline.copy(WINDOW)  # the other transaction has not finished yet
    assert pipeline.guests() == []
    pipeline.copy(NEXT)
    assert pipeline.guests() == [(1, "Slow", "run1")]


def test_types_survive_the_journey(pipeline: Pipeline) -> None:
    pipeline.add_guest(1, "Smith", HOUR)
    pipeline.simulator.execute(
        "INSERT INTO stays (stay_no, guest_no, hotel_code, status, room_type, package_code,"
        " nightly_rate, arrival_date, departure_date, adults, updated_at)"
        " VALUES (1, 1, 'YRK', 'R', 'suite', 'RO', 100.10, '2030-01-01', '2030-01-02', 2, %s)",
        [HOUR],
    )
    pipeline.copy(WINDOW)
    row = pipeline.db.execute(
        "SELECT nightly_rate, typeof(nightly_rate), typeof(arrival_date), typeof(updated_at),"
        " booking_ref FROM raw_test.pms.stays"
    ).fetchone()
    assert row == (
        Decimal("100.10"),
        "DECIMAL(10,2)",
        "DATE",
        "TIMESTAMP WITH TIME ZONE",
        None,
    )


def test_a_new_column_is_added(pipeline: Pipeline) -> None:
    pipeline.add_guest(1, "Smith", HOUR)
    pipeline.copy(WINDOW)
    with connect("pms", "postgres") as admin:
        admin.execute("ALTER TABLE guests ADD COLUMN nickname text")
        try:
            pipeline.add_guest(2, "Jones", NEXT.start + timedelta(minutes=30))
            admin.execute("UPDATE guests SET nickname = 'Jo', updated_at = now() WHERE guest_no=2")
            admin.execute("ALTER TABLE guests DISABLE TRIGGER set_updated_at")
            admin.execute(
                "UPDATE guests SET updated_at = %s WHERE guest_no = 2",
                [NEXT.start + timedelta(minutes=30)],
            )
            pipeline.copy(NEXT)
        finally:
            admin.execute("ALTER TABLE guests ENABLE TRIGGER set_updated_at")
            admin.execute("ALTER TABLE guests DROP COLUMN nickname")
    found = pipeline.db.execute(
        "SELECT last_name, nickname FROM raw_test.pms.guests ORDER BY guest_no"
    ).fetchall()
    assert found == [("Smith", None), ("Jones", "Jo")]


def test_deleted_rows_are_found(pipeline: Pipeline) -> None:
    before = datetime.now(UTC) - timedelta(hours=2)
    recent = Window(before - timedelta(hours=1), before + timedelta(hours=1))
    pipeline.add_guest(1, "Stays", before)
    pipeline.add_guest(2, "Goes", before)
    pipeline.copy(recent)
    pipeline.simulator.execute("DELETE FROM guests WHERE guest_no = 2")
    pipeline.copy(recent, read=pms.extract_keys)
    missing = pipeline.loader.count_missing("pms", "guests", pms.key_list("guests"), "guest_no")
    assert missing == 1


def test_types_we_do_not_know_are_refused() -> None:
    with connect("pms", "pms_reader") as reader:
        query = psycopg.sql.SQL("SELECT {} AS place").format(psycopg.sql.SQL("point(1, 2)"))
        with pytest.raises(ValueError, match="type we don't handle yet: point"):
            pms.read_table(reader, query, [])


def test_the_aws_catalogue_matches_the_real_tables() -> None:
    """Terraform can't read the database, so its list of columns is a file."""
    names = {
        "bool": "boolean",
        "int32": "int",
        "int64": "bigint",
        "date32[day]": "date",
        "timestamp[us, tz=UTC]": "timestamp",
    }
    top = Path(__file__).parents[3]
    listed = json.loads((top / "infra/modules/glue_catalog/pms_tables.json").read_text())
    assert listed.keys() == pms.TABLES.keys()
    with connect("pms", "pms_reader") as reader:
        for table, columns in listed.items():
            query = sql.SQL("SELECT * FROM {} LIMIT 0").format(sql.Identifier(table))
            schema = pms.read_table(reader, query, []).schema
            kinds = [str(field.type).replace("128", "").replace(", 2)", ",2)") for field in schema]
            real = [names.get(kind, kind) for kind in kinds]
            assert [c["name"] for c in columns] == schema.names, table
            assert [c["type"] for c in columns] == real, table
