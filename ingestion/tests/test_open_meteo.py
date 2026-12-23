from datetime import date
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from acme_ingestion.core.checking import TooManyRejectedError
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.sources import open_meteo

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

GOOD = {name: 1.0 for name in open_meteo.VALUES} | {"weather_code": 3}


def reply(days: list[str], **changed: list[Any]) -> dict[str, Any]:
    return {"daily": {"time": days, **{n: [v] * len(days) for n, v in GOOD.items()}, **changed}}


def extract(s3: "S3Client", body: dict[str, Any], days: open_meteo.HotelDays) -> Manifest:
    asked: list[httpx.Request] = []

    def service(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json=body)

    writer = RawWriter(s3, BUCKET, code_version="test")
    with WebClient("https://example.test", transport=httpx.MockTransport(service)) as client:
        manifest = open_meteo.extract_weather(client, writer, days, 55.9, -3.1, "run1")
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
