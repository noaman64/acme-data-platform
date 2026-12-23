"""Loading a raw table again from what S3 still holds."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

import duckdb
import pyarrow as pa
import pytest
from acme_ingestion import jobs
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.windows import Window, daily_windows

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

DAYS = list(daily_windows(date(2026, 10, 1), date(2026, 10, 4)))


@pytest.fixture
def warehouse(
    monkeypatch: pytest.MonkeyPatch, s3: "S3Client"
) -> Iterator[duckdb.DuckDBPyConnection]:
    """An empty database in memory, in place of MotherDuck."""
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setattr(jobs, "read_setting", lambda settings, name: BUCKET)
    with duckdb.connect(":memory:") as connection:
        connection.execute("ATTACH ':memory:' AS raw_dev")
        monkeypatch.setattr(duckdb, "connect", lambda *_, **__: connection.cursor())
        yield connection


def count(db: duckdb.DuckDBPyConnection, table: str) -> Any:
    return db.execute(f"SELECT count(*) FROM raw_dev.{table}").fetchall()[0][0]


def test_loads_every_batch_and_can_be_repeated(
    s3: "S3Client", warehouse: duckdb.DuckDBPyConnection
) -> None:
    writer = RawWriter(s3, BUCKET, code_version="test")
    for day in DAYS:
        writer.write("frankfurter", "rates", day, "run1", [{"quote": "EUR"}, {"quote": "USD"}])
    for _ in range(2):
        assert jobs.reload_from_s3("frankfurter", "rates", "token") == 6
        assert count(warehouse, "frankfurter.rates") == 6


def test_loads_parquet_files(s3: "S3Client", warehouse: duckdb.DuckDBPyConnection) -> None:
    writer = RawWriter(s3, BUCKET, code_version="test")
    for day in DAYS:
        writer.write_table("pms", "stays", day, "run1", pa.table({"stay_id": [1, 2]}))
    assert jobs.reload_from_s3("pms", "stays", "token") == 6
    assert count(warehouse, "pms.stays") == 6


def test_someone_who_was_deleted_does_not_come_back(
    s3: "S3Client", warehouse: duckdb.DuckDBPyConnection
) -> None:
    """Loyalty sends its whole list each time, so only the newest copy may be loaded."""
    writer = RawWriter(s3, BUCKET, code_version="test")
    # Its folder is named after its first day, so the newest copy is not the last folder.
    newest = Window(datetime(2026, 9, 1, tzinfo=UTC), datetime(2026, 11, 1, tzinfo=UTC))
    writer.write("loyalty", "members", DAYS[0], "run1", [{"member_no": 1}, {"member_no": 2}])
    writer.write("loyalty", "members", newest, "run2", [{"member_no": 1}])
    assert jobs.reload_from_s3("loyalty", "members", "token") == 1


def test_only_the_newest_list_of_ids_is_loaded(
    s3: "S3Client", warehouse: duckdb.DuckDBPyConnection
) -> None:
    writer = RawWriter(s3, BUCKET, code_version="test")
    for day in DAYS:
        writer.write_table("pms", "stays_keys", day, "run1", pa.table({"stay_id": [1]}))
    assert jobs.reload_from_s3("pms", "stays_keys", "token") == 1


def test_says_when_there_is_nothing_to_load(
    s3: "S3Client", warehouse: duckdb.DuckDBPyConnection
) -> None:
    with pytest.raises(ValueError, match="holds nothing for pms nope"):
        jobs.reload_from_s3("pms", "nope", "token")
