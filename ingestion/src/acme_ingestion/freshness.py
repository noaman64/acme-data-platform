"""Checks that each final table was updated by its target time.

dbt saves a record of every table it builds, and Airflow copies it to S3. Reading those
records says when a table was updated without using any of the warehouse's daily allowance.
"""

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import boto3
import duckdb

from acme_ingestion.core.settings import Settings
from acme_ingestion.jobs import read_setting

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)


class Build(NamedTuple):
    """One time that dbt built a table and ran its tests."""

    table: str
    finished_at: datetime
    passed: bool


def read_targets(manifest: Path) -> dict[str, time]:
    """The time each table must be updated by, from dbt's list of tables."""
    nodes = json.loads(manifest.read_text())["nodes"].values()
    return {
        node["name"]: time.fromisoformat(node["config"]["meta"]["update_by_utc"])
        for node in nodes
        if node["resource_type"] == "model" and "update_by_utc" in node["config"].get("meta", {})
    }


def check_targets(manifest: Path, day: date) -> list[dict[str, Any]]:
    """Compare each table with its target for one day. Doesn't use the warehouse."""
    targets = read_targets(manifest)
    if not targets:
        raise ValueError("No table has a target. Build the Airflow image again")
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    builds = find_builds(s3, read_setting(settings, "artifacts_bucket"), day, targets)
    return compare(targets, builds, day, datetime.now(UTC))


def find_builds(s3: "S3Client", bucket: str, day: date, tables: Iterable[str]) -> list[Build]:
    """Every time dbt built one of these tables on this day, from the records in S3."""
    start = datetime.combine(day, time(), tzinfo=UTC)
    names = set(tables)
    builds = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="dbt/"):
        for item in page.get("Contents", []):
            key = item["Key"]
            if (
                key.endswith("/run_results.json")
                and start <= item["LastModified"] < start + timedelta(days=1)
                # Each step's folder is named after its table. This saves reading the others.
                and any(name in key for name in names)
            ):
                record = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
                builds += [build for build in read_builds(record) if build.table in names]
    return builds


def read_builds(record: Mapping[str, Any]) -> list[Build]:
    """The tables in one of dbt's records. A table only passes if all its tests did."""
    finished_at = datetime.fromisoformat(record["metadata"]["generated_at"])
    results = record["results"]
    # A test that only warns doesn't stop the table being used.
    passed = all(result["status"] in ("success", "pass", "warn") for result in results)
    return [
        Build(result["unique_id"].split(".")[-1], finished_at, passed)
        for result in results
        if result["unique_id"].startswith("model.")
    ]


def compare(
    targets: Mapping[str, time], builds: Sequence[Build], day: date, now: datetime
) -> list[dict[str, Any]]:
    """One result per table. Times are text, because Airflow passes them between steps."""
    results = []
    for table, due in sorted(targets.items()):
        target_at = datetime.combine(day, due, tzinfo=UTC)
        if now < target_at:
            continue  # it still has time
        own = sorted((b for b in builds if b.table == table), key=lambda b: b.finished_at)
        on_time = [build for build in own if build.finished_at <= target_at]
        if on_time and on_time[-1].passed:
            updated_at, reason = on_time[-1].finished_at, "on time"
        elif late := [b for b in own if b.finished_at > target_at and b.passed]:
            updated_at, reason = late[0].finished_at, "updated late"
        else:
            updated_at, reason = None, "a test or the build failed" if own else "not updated"
        minutes = int((updated_at - target_at).total_seconds() // 60) if updated_at else None
        results.append(
            {
                "day": day.isoformat(),
                "table_name": table,
                "target_at": target_at.isoformat(),
                "updated_at": updated_at.isoformat() if updated_at else None,
                "is_met": reason == "on time",
                "minutes_late": None if minutes is None else max(minutes, 0),
                "reason": reason,
                "checked_at": now.isoformat(),
            }
        )
    return results


def save_results(results: Sequence[Mapping[str, Any]], motherduck_token: str) -> None:
    """Keep the results in the warehouse, to show how often the targets are met."""
    settings = Settings()
    with duckdb.connect("md:", config={"motherduck_token": motherduck_token}) as connection:
        write_results(connection, f"raw_{settings.acme_env}", results)


def write_results(
    connection: duckdb.DuckDBPyConnection, database: str, results: Sequence[Mapping[str, Any]]
) -> None:
    """Checking a day again replaces its results."""
    if not results:
        return
    connection.execute(f"CREATE SCHEMA IF NOT EXISTS {database}.ops")
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {database}.ops.slo_daily (
            day DATE NOT NULL,
            table_name VARCHAR NOT NULL,
            target_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ,
            is_met BOOLEAN NOT NULL,
            minutes_late INTEGER,
            reason VARCHAR NOT NULL,
            checked_at TIMESTAMPTZ NOT NULL
        )"""
    )
    names = list(results[0])
    marks = ", ".join([f"({', '.join('?' * len(names))})"] * len(results))
    connection.execute("BEGIN TRANSACTION")
    try:
        connection.execute(
            f"DELETE FROM {database}.ops.slo_daily WHERE day = ?", [results[0]["day"]]
        )
        # One command for them all, because each one is a trip to the warehouse and back.
        connection.execute(
            f"INSERT INTO {database}.ops.slo_daily ({', '.join(names)}) VALUES {marks}",
            [result[name] for result in results for name in names],
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    log.info("targets saved", extra={"rows": len(results)})
