"""The replies here were copied from the real service on 2026-12-22."""

import gzip
import json
from datetime import date
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from acme_ingestion.core.checking import TooManyRejectedError
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import daily_windows
from acme_ingestion.sources.frankfurter import BASE_URL, extract_rates

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

THURSDAY = date(2026, 10, 1)
SATURDAY = date(2026, 10, 3)
THURSDAY_RATES: list[dict[str, Any]] = [
    {"date": "2026-10-01", "base": "GBP", "quote": "EUR", "rate": 1.1713},
    {"date": "2026-10-01", "base": "GBP", "quote": "USD", "rate": 1.3234},
]
# What the service sends when asked for a Saturday: Friday's rates.
FRIDAY_RATES: list[dict[str, Any]] = [
    {"date": "2026-10-02", "base": "GBP", "quote": "EUR", "rate": 1.176},
    {"date": "2026-10-02", "base": "GBP", "quote": "USD", "rate": 1.3201},
]


def run(s3: "S3Client", day: date, reply: Any) -> tuple[Manifest, httpx.Request]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=reply)

    window = next(daily_windows(day, date.fromordinal(day.toordinal() + 1)))
    writer = RawWriter(s3, BUCKET, code_version="test")
    with WebClient(BASE_URL, transport=httpx.MockTransport(handler)) as client:
        return extract_rates(client, writer, window, "run1"), requests[0]


def saved(s3: "S3Client", area: str) -> list[Any]:
    """Every record saved under a folder."""
    found = s3.list_objects_v2(Bucket=BUCKET, Prefix=f"{area}/").get("Contents", [])
    bodies = [
        s3.get_object(Bucket=BUCKET, Key=item["Key"])["Body"].read()
        for item in found
        if item["Key"].endswith(".gz")
    ]
    return [json.loads(line) for body in bodies for line in gzip.decompress(body).splitlines()]


def test_saves_a_working_day(s3: "S3Client") -> None:
    manifest, request = run(s3, THURSDAY, THURSDAY_RATES)
    assert manifest.rows == 2
    assert saved(s3, "raw") == THURSDAY_RATES
    assert dict(request.url.params) == {
        "base": "GBP",
        "quotes": "EUR,USD",
        "providers": "ECB",
        "date": "2026-10-01",
    }


def test_weekend_does_not_save_fridays_rate_again(s3: "S3Client") -> None:
    manifest, _ = run(s3, SATURDAY, FRIDAY_RATES)
    assert manifest.rows == 0
    assert saved(s3, "raw") == []


def test_no_rates_at_all_is_an_empty_batch(s3: "S3Client") -> None:
    assert run(s3, THURSDAY, [])[0].rows == 0


@pytest.mark.parametrize("bad_rate", [-1, 0, "1.17", None])
def test_a_bad_record_is_kept_in_quarantine_and_stops_the_batch(
    s3: "S3Client", bad_rate: Any
) -> None:
    broken = {**THURSDAY_RATES[0], "rate": bad_rate}
    with pytest.raises(TooManyRejectedError):
        run(s3, THURSDAY, [broken, THURSDAY_RATES[1]])
    (rejected,) = saved(s3, "quarantine")
    assert rejected["record"] == broken
    assert rejected["reasons"][0].startswith("rate:")
    assert s3.list_objects_v2(Bucket=BUCKET, Prefix="raw/")["KeyCount"] == 0


def test_a_missing_currency_is_an_error(s3: "S3Client") -> None:
    with pytest.raises(ValueError, match="one rate each"):
        run(s3, THURSDAY, THURSDAY_RATES[:1])


def test_a_later_date_is_an_error(s3: "S3Client") -> None:
    with pytest.raises(ValueError, match="later date"):
        run(s3, THURSDAY, FRIDAY_RATES)


def test_an_unexpected_reply_is_an_error(s3: "S3Client") -> None:
    with pytest.raises(ValueError, match="list"):
        run(s3, THURSDAY, {"message": "hello"})


def test_a_new_field_is_kept(s3: "S3Client") -> None:
    rates = [{**r, "note": "new"} for r in THURSDAY_RATES]
    run(s3, THURSDAY, rates)
    assert saved(s3, "raw") == rates
