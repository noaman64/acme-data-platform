from datetime import date
from typing import TYPE_CHECKING, Any

import duckdb
import httpx
import pytest
from acme_ingestion.core.checking import TooManyRejectedError
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources import open_meteo

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

GOOD = {name: 1.0 for name in open_meteo.VALUES} | {"weather_code": 3}


def reply(days: list[str], **changed: list[Any]) -> dict[str, Any]:
    return {"daily": {"time": days, **{n: [v] * len(days) for n, v in GOOD.items()}, **changed}}


def extract(
    s3: "S3Client", body: dict[str, Any], days: open_meteo.HotelDays, run_id: str = "run1"
) -> Manifest:
    asked: list[httpx.Request] = []

    def service(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json=body)

    writer = RawWriter(s3, BUCKET, code_version="test")
    with WebClient("https://example.test", transport=httpx.MockTransport(service)) as client:
        manifest = open_meteo.extract_weather(client, writer, days, 55.9, -3.1, run_id)
    assert asked[0].url.params["timezone"] == "Europe/London"
    return manifest


def test_reads_the_last_ten_days_again() -> None:
    days = open_meteo.recent_days("EDI", date(2026, 12, 22))
    assert (days.first, days.last) == (date(2026, 12, 13), date(2026, 12, 22))
    # Hotels and days never share a batch, so nothing is replaced by mistake.
    others = [open_meteo.recent_days("YRK", days.last), open_meteo.recent_days("EDI", days.first)]
    assert days.label not in {other.label for other in others}


def test_days_that_are_not_ready_are_left_for_later(s3: "S3Client") -> None:
    days = open_meteo.HotelDays("EDI", date(2026, 12, 21), date(2026, 12, 22))
    body = reply(["2026-12-21", "2026-12-22"], sunshine_duration=[0.0, None])
    assert extract(s3, body, days).rows == 1


def test_missing_days_are_an_error(s3: "S3Client") -> None:
    days = open_meteo.HotelDays("EDI", date(2026, 12, 21), date(2026, 12, 22))
    with pytest.raises(ValueError, match="Asked for 2 days but got 1"):
        extract(s3, reply(["2026-12-21"]), days)


def test_impossible_weather_is_refused(s3: "S3Client") -> None:
    """For example, if the service switched to Fahrenheit."""
    days = open_meteo.HotelDays("EDI", date(2026, 12, 22), date(2026, 12, 22))
    with pytest.raises(TooManyRejectedError):
        extract(s3, reply(["2026-12-22"], temperature_2m_max=[70.0]), days)


def test_running_a_day_again_replaces_only_that_hotels_batch(s3: "S3Client") -> None:
    db = duckdb.connect()
    db.execute("ATTACH ':memory:' AS raw_test")
    loader = DuckDBLoader(db, "raw_test", s3, BUCKET)
    day = date(2026, 12, 22)
    edinburgh, york = (open_meteo.HotelDays(hotel, day, day) for hotel in ("EDI", "YRK"))
    loader.load_batch(extract(s3, reply(["2026-12-22"]), york))
    for run_id in ("run1", "run2", "run3"):
        corrected = reply(["2026-12-22"], precipitation_sum=[float(run_id[-1])])
        loader.load_batch(extract(s3, corrected, edinburgh, run_id))
    found = db.execute(
        """SELECT record->>'hotel_code', (record->>'precipitation_sum')::DOUBLE, _run_id
            FROM raw_test.open_meteo.daily_weather ORDER BY ALL"""
    ).fetchall()
    assert found == [("EDI", 3.0, "run3"), ("YRK", 1.0, "run1")]
