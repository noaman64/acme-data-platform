import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import pytest
from acme_ingestion import freshness
from acme_ingestion.freshness import Build

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

DAY = date(2026, 12, 23)
SEVEN = {"fct_bookings": time(7)}
CHECKED = datetime(2026, 12, 23, 7, 5, tzinfo=UTC)


def built(hour: int, passed: bool = True) -> Build:
    return Build("fct_bookings", datetime(2026, 12, 23, hour, tzinfo=UTC), passed)


@pytest.mark.parametrize(
    ("builds", "is_met", "minutes_late", "reason"),
    [
        ([built(1)], True, 0, "on time"),
        ([built(7)], True, 0, "on time"),
        ([built(1), built(9)], True, 0, "on time"),
        ([built(9)], False, 120, "updated late"),
        # The bad build replaced the good one, so the table was wrong at 07:00.
        ([built(1), built(6, passed=False)], False, None, "a test or the build failed"),
        ([built(6, passed=False), built(8)], False, 60, "updated late"),
        ([], False, None, "not updated"),
    ],
)
def test_compares_each_table_with_its_target(
    builds: list[Build], is_met: bool, minutes_late: int | None, reason: str
) -> None:
    [result] = freshness.compare(SEVEN, builds, DAY, CHECKED)
    assert (result["is_met"], result["minutes_late"], result["reason"]) == (
        is_met,
        minutes_late,
        reason,
    )


def test_a_table_that_still_has_time_is_left_out() -> None:
    early = datetime(2026, 12, 23, 6, 59, tzinfo=UTC)
    assert freshness.compare(SEVEN, [], DAY, early) == []


def dbt_record(table: str, *statuses: str) -> dict[str, Any]:
    names = [f"model.acme.{table}", f"test.acme.not_null_{table}_id.abc123"]
    return {
        "metadata": {"generated_at": "2026-12-23T01:02:03.456789Z"},
        "results": [
            {"unique_id": name, "status": status}
            for name, status in zip(names, statuses, strict=True)
        ],
    }


@pytest.mark.parametrize(("test", "passed"), [("pass", True), ("warn", True), ("fail", False)])
def test_a_table_only_passes_if_its_tests_do(test: str, passed: bool) -> None:
    [build] = freshness.read_builds(dbt_record("fct_bookings", "success", test))
    assert build == Build(
        "fct_bookings", datetime(2026, 12, 23, 1, 2, 3, 456789, tzinfo=UTC), passed
    )


def test_finds_the_builds_saved_on_that_day(s3: "S3Client") -> None:
    for step, table in (("build.fct_bookings.build", "fct_bookings"), ("build.other", "other")):
        s3.put_object(
            Bucket=BUCKET,
            Key=f"dbt/run1/{step}/run_results.json",
            Body=json.dumps(dbt_record(table, "success", "pass")),
        )
    # The pretend S3 gives files today's date.
    today = datetime.now(UTC).date()
    assert [b.table for b in freshness.find_builds(s3, BUCKET, today, SEVEN)] == ["fct_bookings"]
    assert freshness.find_builds(s3, BUCKET, today - timedelta(days=1), SEVEN) == []


def test_reads_the_targets_that_dbt_lists(tmp_path: Path) -> None:
    def node(name: str, kind: str, meta: dict[str, str]) -> dict[str, Any]:
        return {"name": name, "resource_type": kind, "config": {"meta": meta}}

    manifest = tmp_path / "manifest.json"
    nodes = {
        "a": node("fct_bookings", "model", {"update_by_utc": "07:00"}),
        "b": node("stg_bookings", "model", {"owner": "data-platform"}),
        "c": node("not_null", "test", {}),
    }
    manifest.write_text(json.dumps({"nodes": nodes}))
    assert freshness.read_targets(manifest) == SEVEN


def test_an_old_image_without_targets_is_an_error(tmp_path: Path) -> None:
    """Otherwise nothing would be checked, and nobody would know."""
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"nodes": {}}')
    with pytest.raises(ValueError, match="Build the Airflow image again"):
        freshness.check_targets(manifest, DAY)


def test_checking_a_day_again_replaces_its_results() -> None:
    late = freshness.compare(SEVEN, [], DAY, CHECKED)
    met = freshness.compare(SEVEN, [built(1)], DAY, CHECKED)
    day_before = freshness.compare(SEVEN, [], DAY - timedelta(days=1), CHECKED)
    with duckdb.connect(":memory:") as db:
        db.execute("ATTACH ':memory:' AS raw_test")
        for results in (day_before, late, met, []):
            freshness.write_results(db, "raw_test", results)
        saved = db.execute(
            "SELECT day, is_met, epoch(updated_at) FROM raw_test.ops.slo_daily ORDER BY day"
        ).fetchall()
    assert saved == [
        (DAY - timedelta(days=1), False, None),
        (DAY, True, datetime(2026, 12, 23, 1, tzinfo=UTC).timestamp()),
    ]
