"""The Snowflake loader must behave like the DuckDB one. Uses a pretend Snowflake."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pytest
from acme_ingestion import alerts, jobs
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter, manifest_key, read_manifest
from acme_ingestion.core.windows import daily_windows
from acme_ingestion.loaders.snowflake_connection import key_text
from acme_ingestion.loaders.snowflake_loader import SnowflakeLoader

from .conftest import BUCKET
from .fake_snowflake import FakeSnowflake
from .test_snowflake_migrations import MIGRATIONS

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

DAY_1, DAY_2 = daily_windows(date(2026, 10, 1), date(2026, 10, 3))
RATES: list[dict[str, Any]] = [{"quote": "EUR", "rate": 1.1713}, {"quote": "USD", "rate": 1.3234}]

STORED = """SELECT record->>'quote', _run_id FROM raw_test.frankfurter.rates ORDER BY ALL"""
STATUSES = "SELECT status, rows_loaded FROM raw_test.ops.ingestion_runs ORDER BY recorded_at"
GUESTS = "SELECT guest_no, town, _run_id FROM raw_test.pms.guests ORDER BY ALL"


@pytest.fixture
def snowflake(s3: "S3Client") -> Iterator[FakeSnowflake]:
    fake = FakeSnowflake(s3, BUCKET)
    for command in MIGRATIONS[1].commands("test", BUCKET):  # makes ops.ingestion_runs
        fake.execute(command)
    fake.commands.clear()
    yield fake
    fake.db.close()


@pytest.fixture
def loader(snowflake: FakeSnowflake, s3: "S3Client") -> SnowflakeLoader:
    return SnowflakeLoader(snowflake, "raw_test", s3, BUCKET)


def collect(s3: "S3Client", run_id: str, records: list[dict[str, Any]], day: Any = DAY_1) -> None:
    RawWriter(s3, BUCKET, code_version="test").write("frankfurter", "rates", day, run_id, records)


def manifest(s3: "S3Client", day: Any = DAY_1) -> Manifest:
    return read_manifest(s3, BUCKET, manifest_key("frankfurter", "rates", day))


def collect_guests(
    s3: "S3Client", run_id: str, table: pa.Table, entity: str = "guests", day: Any = DAY_1
) -> Manifest:
    writer = RawWriter(s3, BUCKET, code_version="test")
    return writer.write_table("pms", entity, day, run_id, table)


def guests(numbers: list[int], **more: Any) -> pa.Table:
    times = pa.array([datetime(2026, 10, 1, tzinfo=UTC)] * len(numbers), pa.timestamp("us", "UTC"))
    towns = pa.array(["Bath"] * len(numbers), pa.string())
    known = {"guest_no": pa.array(numbers, pa.int32()), "town": towns, "updated_at": times}
    return pa.table({**known, **more})


def test_loads_a_batch(s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader) -> None:
    collect(s3, "run1", RATES)
    assert loader.load_batch(manifest(s3)) == 2
    assert snowflake.rows(STORED) == [("EUR", "run1"), ("USD", "run1")]
    assert snowflake.rows(STATUSES) == [("loaded", 2)]
    ((file, start),) = snowflake.rows(
        "SELECT DISTINCT _source_file, _window_start FROM raw_test.frankfurter.rates"
    )
    assert file == manifest(s3).files[0].key
    assert start == DAY_1.start


def test_loading_the_same_batch_again_adds_nothing(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "run1", RATES)
    for _ in range(3):
        assert loader.load_batch(manifest(s3)) == 2
    assert snowflake.rows(STORED) == [("EUR", "run1"), ("USD", "run1")]


def test_collecting_a_day_again_replaces_it(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "other-day", RATES, DAY_2)
    loader.load_batch(manifest(s3, DAY_2))
    for run_id in ("run1", "run2"):
        collect(s3, run_id, RATES)
        loader.load_batch(manifest(s3))
    assert [row[1] for row in snowflake.rows(STORED)] == ["other-day", "run2"] * 2


def test_an_empty_batch_clears_the_earlier_copy(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    collect(s3, "run2", [])
    assert loader.load_batch(manifest(s3)) == 0
    assert snowflake.rows(STORED) == []


@pytest.mark.parametrize("step", ["^COPY", "^INSERT INTO raw_test.frankfurter"])
def test_a_failed_load_keeps_the_earlier_copy(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader, step: str
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    collect(s3, "run2", RATES)
    snowflake.fail_on = step
    with pytest.raises(RuntimeError):
        loader.load_batch(manifest(s3))
    assert [row[1] for row in snowflake.rows(STORED)] == ["run1", "run1"]
    assert snowflake.rows(STATUSES) == [("loaded", 2), ("failed", 0)]


def test_a_changed_file_is_refused(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "run1", RATES)
    batch = manifest(s3)
    s3.put_object(Bucket=BUCKET, Key=batch.files[0].key, Body=b"changed")
    with pytest.raises(ValueError, match="does not match"):
        loader.load_batch(batch)
    assert snowflake.rows(STORED) == []


def test_missing_rows_undo_the_load(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "run1", RATES)
    batch = manifest(s3)
    wrong = batch.files[0].model_copy(update={"rows": 3})
    with pytest.raises(ValueError, match="Loaded 2 rows but expected 3"):
        loader.load_batch(batch.model_copy(update={"files": [wrong]}))
    assert snowflake.rows(STORED) == []


def test_loads_many_batches_together(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "old", RATES)
    old = manifest(s3)
    collect(s3, "new", RATES[:1])
    collect(s3, "day2", RATES, DAY_2)
    batches = [manifest(s3, DAY_2), manifest(s3), old]
    for _ in range(2):
        assert loader.load_batches(batches) == 3
    assert snowflake.rows(STORED) == [("EUR", "day2"), ("EUR", "new"), ("USD", "day2")]
    assert loader.load_batches([]) == 0
    assert loader.loaded_runs("frankfurter", "rates") == {"day2", "new"}
    assert loader.newest_loaded("frankfurter", "rates") == batches[0].extracted_at
    assert loader.newest_loaded("frankfurter", "other") is None


def test_check_notices_a_missing_row(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    loader.check_batch(manifest(s3))
    snowflake.db.execute("DELETE FROM raw_test.frankfurter.rates WHERE record->>'quote' = 'EUR'")
    with pytest.raises(ValueError, match="Expected 2 rows"):
        loader.check_batch(manifest(s3))


def test_parquet_columns_are_kept_and_new_ones_added(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    for _ in range(2):
        loader.load_batch(collect_guests(s3, "run1", guests([1, 2])))
    assert snowflake.rows(GUESTS) == [(1, "Bath", "run1"), (2, "Bath", "run1")]

    spent = pa.array([Decimal("1.50")], pa.decimal128(10, 2))
    loader.load_batch(collect_guests(s3, "run2", guests([3], spent=spent), day=DAY_2))
    # An older file, without the new column, still loads.
    loader.load_batch(collect_guests(s3, "run3", guests([1])))
    assert snowflake.rows("SELECT guest_no, spent FROM raw_test.pms.guests ORDER BY 1") == [
        (1, None),
        (3, Decimal("1.50")),
    ]
    types = {row[0]: row[1] for row in snowflake.rows("DESCRIBE raw_test.pms.guests")}
    assert (types["spent"], types["updated_at"]) == ("DECIMAL(10,2)", "TIMESTAMP WITH TIME ZONE")


def test_an_empty_parquet_file_still_makes_the_table(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    assert loader.load_batch(collect_guests(s3, "run1", guests([]))) == 0
    assert snowflake.rows(GUESTS) == []


def test_finds_guests_that_are_no_longer_listed(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    loader.load_batch(collect_guests(s3, "run1", guests([1, 2, 3])))
    for run_id, day, numbers in (("list1", DAY_1, [1, 2, 3]), ("list2", DAY_2, [1, 3])):
        listed = pa.table({"guest_no": pa.array(numbers, pa.int32())})
        newest = collect_guests(s3, run_id, listed, "guests_keys", day)
        loader.load_batch(newest)
    loader.keep_only(newest)
    assert loader.count_missing("pms", "guests", "guests_keys", "guest_no") == 1


def test_a_type_we_do_not_know_is_refused(s3: "S3Client", loader: SnowflakeLoader) -> None:
    odd = pa.table({"guest_no": pa.array([1.5], pa.float64())})
    with pytest.raises(ValueError, match="type we don't handle"):
        loader.load_batch(collect_guests(s3, "run1", odd))


def test_unsafe_names_are_refused(loader: SnowflakeLoader) -> None:
    with pytest.raises(ValueError, match="name in SQL"):
        loader.ensure_raw_table("x; drop table y", "rates")


def test_a_run_record_says_what_happened(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    writer = RawWriter(s3, BUCKET, code_version="abc123")
    bad = [{"record": {"quote": "???"}, "reasons": ["quote: unknown"]}]
    writer.write_rejected("frankfurter", "rates", DAY_1, "run1", bad)
    first = writer.write("frankfurter", "rates", DAY_1, "run1", RATES)
    second = writer.write("frankfurter", "rates", DAY_2, "run1", [])
    loader.load_batch(first)
    loader.load_batches([second])
    assert snowflake.rows(
        """SELECT label, status, rows_extracted, rows_rejected, rows_loaded, code_version, columns
            FROM raw_test.ops.ingestion_runs ORDER BY label"""
    ) == [
        (DAY_1.label, "loaded", 3, 1, 2, "abc123", ["quote", "rate"]),
        (DAY_2.label, "loaded", 0, 0, 0, "abc123", []),
    ]
    times = "SELECT min(extract_seconds) >= 0, min(load_seconds) >= 0, min(bytes) = 0"
    assert snowflake.rows(f"{times} FROM raw_test.ops.ingestion_runs") == [(True, True, True)]


def test_a_column_added_anywhere_does_not_shift_the_values(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    runs = "raw_test.ops.ingestion_runs"
    snowflake.db.execute(f"ALTER TABLE {runs} RENAME TO old_runs")
    snowflake.db.execute(
        f"CREATE TABLE {runs} AS SELECT NULL::VARCHAR AS note, * FROM raw_test.ops.old_runs"
    )
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    found = snowflake.rows(f"SELECT note, source, run_id, rows_loaded, columns FROM {runs}")
    assert found == [(None, "frankfurter", "run1", 2, ["quote", "rate"])]


def test_records_made_before_the_new_columns_are_not_news(
    s3: "S3Client", snowflake: FakeSnowflake, loader: SnowflakeLoader
) -> None:
    collect(s3, "run1", RATES)
    loader.load_batch(manifest(s3))
    snowflake.db.execute("UPDATE raw_test.ops.ingestion_runs SET columns = NULL")
    loader.load_batch(manifest(s3))
    # Nothing to compare with yet, so the old columns are not reported as new.
    assert loader.new_columns == {}


def test_a_new_column_is_reported_once(
    s3: "S3Client", loader: SnowflakeLoader, monkeypatch: pytest.MonkeyPatch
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


def test_accepts_a_key_with_or_without_its_first_and_last_lines() -> None:
    dashes = "-----"
    assert key_text(f"{dashes}BEGIN{dashes}\nabc\ndef\n{dashes}END{dashes}\n") == "abcdef"
    assert key_text("abcdef") == "abcdef"
