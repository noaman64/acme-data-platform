from collections.abc import Iterator
from datetime import date
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import duckdb
import pytest
from acme_ingestion import alerts, jobs
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter, manifest_key, read_manifest
from acme_ingestion.core.windows import daily_windows
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

DAY_1, DAY_2 = daily_windows(date(2026, 10, 1), date(2026, 10, 3))
RATES: list[dict[str, Any]] = [{"quote": "EUR", "rate": 1.1713}, {"quote": "USD", "rate": 1.3234}]


@pytest.fixture
def db() -> Iterator[duckdb.DuckDBPyConnection]:
    """An empty database in memory, so MotherDuck is never reached."""
    with duckdb.connect(":memory:") as connection:
        connection.execute("ATTACH ':memory:' AS raw_test")
        yield connection


@pytest.fixture
def loader(db: duckdb.DuckDBPyConnection, s3: "S3Client") -> DuckDBLoader:
    return DuckDBLoader(db, "raw_test", s3, BUCKET)


def collect(s3: "S3Client", run_id: str, records: list[dict[str, Any]], day: Any = DAY_1) -> None:
    RawWriter(s3, BUCKET, code_version="test").write("frankfurter", "rates", day, run_id, records)


def manifest(s3: "S3Client", day: Any = DAY_1) -> Manifest:
    return read_manifest(s3, BUCKET, manifest_key("frankfurter", "rates", day))


def rows(db: duckdb.DuckDBPyConnection, query: str) -> list[Any]:
    return db.execute(query).fetchall()


STORED = """SELECT record->>'quote', (record->>'rate')::DOUBLE, _run_id
            FROM raw_test.frankfurter.rates ORDER BY ALL"""
STATUSES = "SELECT status, rows_loaded FROM raw_test.ops.ingestion_runs ORDER BY recorded_at"


def test_loads_a_batch(s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader) -> None:
    collect(s3, "run1", RATES)
    assert loader.load_batch(manifest(s3)) == 2
    assert rows(db, STORED) == [("EUR", 1.1713, "run1"), ("USD", 1.3234, "run1")]
    assert rows(db, STATUSES) == [("loaded", 2)]


def test_repeating_a_day_replaces_it(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    collect(s3, "other-day", RATES, DAY_2)
    loader.load_batch(manifest(s3, DAY_2))
    for run_id in ("run1", "run2", "run3"):
        collect(s3, run_id, RATES)
        loader.load_batch(manifest(s3))
    assert [row[2] for row in rows(db, STORED)] == ["other-day", "run3", "other-day", "run3"]


def test_an_empty_batch_clears_the_earlier_copy(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    collect(s3, "run2", [])
    assert loader.load_batch(manifest(s3)) == 0
    assert rows(db, STORED) == []


def test_a_failed_load_keeps_the_earlier_copy(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    collect(s3, "run2", RATES)
    # Fails after the old rows were deleted, so only the rollback can save them.
    with patch.object(loader, "_insert", side_effect=OSError), pytest.raises(OSError):
        loader.load_batch(manifest(s3))
    assert [row[2] for row in rows(db, STORED)] == ["run1", "run1"]
    assert rows(db, STATUSES) == [("loaded", 2), ("failed", 0)]


def test_a_changed_file_is_refused(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    collect(s3, "run1", RATES)
    batch = manifest(s3)
    s3.put_object(Bucket=BUCKET, Key=batch.files[0].key, Body=b"changed")
    with pytest.raises(ValueError, match="does not match"):
        loader.load_batch(batch)
    assert rows(db, STORED) == []


def test_check_notices_a_missing_row(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    loader.check_batch(manifest(s3))
    db.execute("DELETE FROM raw_test.frankfurter.rates WHERE record->>'quote' = 'EUR'")
    with pytest.raises(ValueError, match="Expected 2 rows"):
        loader.check_batch(manifest(s3))


def test_a_day_never_collected_is_an_error(s3: "S3Client") -> None:
    with pytest.raises(s3.exceptions.NoSuchKey):
        manifest(s3, DAY_2)


def test_unsafe_names_are_refused(loader: DuckDBLoader) -> None:
    with pytest.raises(ValueError, match="name in SQL"):
        loader.ensure_raw_table("x; drop table y", "rates")


def test_a_run_record_says_what_happened(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    writer = RawWriter(s3, BUCKET, code_version="abc123")
    bad = [{"record": {"quote": "???"}, "reasons": ["quote: unknown"]}]
    writer.write_rejected("frankfurter", "rates", DAY_1, "run1", bad)
    first = writer.write("frankfurter", "rates", DAY_1, "run1", RATES)
    second = writer.write("frankfurter", "rates", DAY_2, "run1", [])
    loader.load_batch(first)
    loader.load_batches([second])
    found = rows(
        db,
        """SELECT label, status, rows_extracted, rows_rejected, rows_loaded, code_version, columns
            FROM raw_test.ops.ingestion_runs ORDER BY label""",
    )
    assert found == [
        (DAY_1.label, "loaded", 3, 1, 2, "abc123", ["quote", "rate"]),
        (DAY_2.label, "loaded", 0, 0, 0, "abc123", []),
    ]
    times = "SELECT min(extract_seconds) >= 0, min(load_seconds) >= 0, min(bytes) = 0"
    assert rows(db, f"{times} FROM raw_test.ops.ingestion_runs") == [(True, True, True)]


def test_records_made_before_the_new_columns_are_kept(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    for name in ("label", "rows_rejected", "extract_seconds", "load_seconds", "columns"):
        db.execute(f"ALTER TABLE raw_test.ops.ingestion_runs DROP COLUMN {name}")
    newer = DuckDBLoader(db, "raw_test", s3, BUCKET)
    newer.load_batch(manifest(s3))
    counted = "SELECT count(*), count(rows_rejected) FROM raw_test.ops.ingestion_runs"
    assert rows(db, counted) == [(2, 1)]
    # Nothing to compare with yet, so the old columns are not reported as new.
    assert newer.new_columns == {}


def test_tables_may_have_columns_from_a_newer_version(
    s3: "S3Client", db: duckdb.DuckDBPyConnection, loader: DuckDBLoader
) -> None:
    """Otherwise every load fails after going back to an earlier version."""
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    db.execute("ALTER TABLE raw_test.ops.ingestion_runs ADD COLUMN from_the_future VARCHAR")
    db.execute("ALTER TABLE raw_test.frankfurter.rates ADD COLUMN from_the_future VARCHAR")
    loader.load_batch(manifest(s3))
    loader.load_batches([manifest(s3)])
    assert rows(db, "SELECT DISTINCT status FROM raw_test.ops.ingestion_runs") == [("loaded",)]


def test_a_new_column_is_reported_once(
    s3: "S3Client", loader: DuckDBLoader, monkeypatch: pytest.MonkeyPatch
) -> None:
    reported: list[Any] = []
    monkeypatch.setattr(alerts, "send", lambda title, details: reported.append(details))
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    for run_id in ("run2", "run3"):
        collect(s3, run_id, [{**rate, "bank": "ECB"} for rate in RATES], DAY_2)
        loader.load_batches([manifest(s3, DAY_2)])
    # A column that goes missing is not new when it comes back.
    collect(s3, "run4", RATES)
    loader.load_batch(manifest(s3))
    jobs.report_new_columns(loader)
    assert [(r["Table"], r["Columns"]) for r in reported] == [("frankfurter.rates", "bank")]
