"""The outside companies, from a real database, through their web services, to a warehouse.

The services misbehave far more often than usual here, and nothing may be lost.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from random import Random
from typing import Any

import boto3
import duckdb
import httpx
import pytest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import Window
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources import companies
from acme_mock_apis.app import make_app
from acme_mock_apis.trouble import Trouble
from fastapi.testclient import TestClient
from moto import mock_aws

from .conftest import connect
from .test_vendor_apis import database, service  # noqa: F401

SECRETS = {"procurement": ("", "key"), "workforce": ("acme", "secret"), "loyalty": ("", "key")}
YEAR = Window(datetime(2025, 12, 1, tzinfo=UTC), datetime(2027, 6, 1, tzinfo=UTC))


class Forward(httpx.BaseTransport):
    """Hands each request to the service inside this program, instead of a network."""

    def __init__(self, app: TestClient) -> None:
        self._app = app

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        answer = self._app.request(
            request.method,
            request.url.raw_path.decode(),
            headers=dict(request.headers),
            content=request.read(),
        )
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)


class Warehouse:
    def __init__(self) -> None:
        s3 = boto3.client("s3", region_name="eu-west-2")
        s3.create_bucket(
            Bucket="lake", CreateBucketConfiguration={"LocationConstraint": "eu-west-2"}
        )
        self.writer = RawWriter(s3, "lake", code_version="test")
        self.db = duckdb.connect()
        self.db.execute("ATTACH ':memory:' AS raw_test")
        self.loader = DuckDBLoader(self.db, "raw_test", s3, "lake")
        trouble = Trouble(errors=25, slow=0, limit=10_000, random=Random(3))
        self.app = TestClient(make_app(trouble=trouble))

    def copy(self, source: str, window: Window = YEAR, run_id: str = "run1") -> None:
        client = WebClient(
            "http://companies",
            attempts=12,
            auth=companies.COMPANIES[source].sign_in(*SECRETS[source]),
            transport=Forward(self.app),
            sleep=lambda seconds: None,
        )
        with client:
            manifests = companies.extract(source, client, self.writer, window, run_id)
        for manifest in manifests:
            self.loader.load_batch(manifest)
            self.loader.check_batch(manifest)

    def count(self, table: str, key: str) -> Any:
        query = f"SELECT count(*), count(DISTINCT record->>'{key}') FROM raw_test.{table}"
        return self.db.execute(query).fetchone()


@pytest.fixture
def warehouse(
    service: TestClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Warehouse]:
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        yield Warehouse()


def total(table: str) -> int:
    with connect("vendors", "simulator") as simulator:
        row: Any = simulator.execute(f"SELECT count(*) FROM {table}").fetchone()
        return int(row[0])


def test_everything_arrives_once_however_often_it_is_run(warehouse: Warehouse) -> None:
    for run_id in ("run1", "run2", "run3"):
        for source in SECRETS:
            warehouse.copy(source, run_id=run_id)
    for table, name, key in (
        ("procurement.purchase_orders", "procurement.purchase_orders", "id"),
        ("workforce.employees", "workforce.employees", "employeeId"),
        ("loyalty.members", "loyalty.members", "member_no"),
    ):
        expected = total(table)
        assert expected >= 120
        assert warehouse.count(name, key) == (expected, expected)


def test_only_changes_in_the_window_are_read(warehouse: Warehouse) -> None:
    # One order was made each hour from 1am on 1 January. This also covers the 15 minutes before.
    start = datetime(2026, 1, 2, tzinfo=UTC)
    warehouse.copy("procurement", Window(start, start + timedelta(hours=6)))
    assert warehouse.count("procurement.purchase_orders", "id") == (6, 6)
