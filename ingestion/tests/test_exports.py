import csv
import hashlib
import io
import json
from collections.abc import Iterator
from datetime import date
from typing import TYPE_CHECKING

import duckdb
import pytest
from acme_ingestion import exports

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

DAY = date(2026, 12, 21)
FOLDER = "exports/lapsed_guests/date=2026-12-21"


@pytest.fixture
def warehouse() -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect() as connection:
        connection.execute("CREATE SCHEMA marts")
        connection.execute(
            """CREATE TABLE marts.mart_lapsed_guests AS
            SELECT 'g2' AS guest_id, 'hidden-2' AS email, 'Zoë, Ann' AS first_name,
                'Wales' AS home_region, NULL AS loyalty_tier, 'Bath' AS favourite_hotel,
                2 AS stays, DATE '2025-01-04' AS last_stayed_on, 'secret' AS not_exported
            UNION ALL
            SELECT 'g1', 'hidden-1', 'Sam', 'London', 'gold', 'Bath', 1, DATE '2025-02-01', 'x'"""
        )
        yield connection


def test_file_has_the_agreed_columns_and_a_matching_summary(
    s3: "S3Client", warehouse: duckdb.DuckDBPyConnection
) -> None:
    assert exports.export(warehouse, "memory", s3, BUCKET, exports.LAPSED_GUESTS, DAY) == 2
    body = s3.get_object(Bucket=BUCKET, Key=f"{FOLDER}/lapsed_guests.csv")["Body"].read()
    rows = list(csv.DictReader(io.StringIO(body.decode())))
    assert list(rows[0]) == exports.EXPORTS[exports.LAPSED_GUESTS][1]
    assert [row["guest_id"] for row in rows] == ["g1", "g2"]
    assert rows[1]["first_name"] == "Zoë, Ann"
    assert rows[1]["loyalty_tier"] == ""

    summary = json.loads(
        s3.get_object(Bucket=BUCKET, Key=f"{FOLDER}/_manifest.json")["Body"].read()
    )
    assert summary["rows"] == 2
    assert summary["sha256"] == hashlib.sha256(body).hexdigest()


def test_running_again_replaces_the_file(
    s3: "S3Client", warehouse: duckdb.DuckDBPyConnection
) -> None:
    exports.export(warehouse, "memory", s3, BUCKET, exports.LAPSED_GUESTS, DAY)
    warehouse.execute("DELETE FROM marts.mart_lapsed_guests WHERE guest_id = 'g1'")
    assert exports.export(warehouse, "memory", s3, BUCKET, exports.LAPSED_GUESTS, DAY) == 1
    assert s3.list_objects_v2(Bucket=BUCKET)["KeyCount"] == 2
