"""The pretend companies' web services, reading a real database."""

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
import pytest
from acme_mock_apis.app import make_app
from acme_mock_apis.trouble import Trouble
from acme_mock_apis.workforce import TOKEN_SECONDS, Tokens
from fastapi.testclient import TestClient

from .conftest import connect

START = datetime(2026, 1, 1, tzinfo=UTC)
KEY = {"X-Api-Key": "key"}
APP_KEY = {"Authorization": "Api-Key key"}
CLIENT = {"grant_type": "client_credentials", "client_id": "acme", "client_secret": "secret"}


@pytest.fixture(scope="module")
def database() -> Iterator[psycopg.Connection[Any]]:
    with connect("vendors", "simulator") as simulator:
        # Other tests fill this database too. Everything else goes with these.
        for table in ("purchase_orders", "suppliers"):
            simulator.execute(f"DELETE FROM procurement.{table}")
        simulator.execute("DELETE FROM workforce.employees")
        simulator.execute("DELETE FROM loyalty.members")
        simulator.execute(
            "INSERT INTO procurement.suppliers VALUES ('SUP001', 'Example', 'food', 'EUR')"
        )
        for number in range(1, 121):
            when = START + timedelta(hours=number)
            simulator.execute(
                """INSERT INTO procurement.purchase_orders
                    VALUES (%s, 'SUP001', 'EDI', 'issued', '2026-01-01', %s, %s)""",
                [number, when, when],
            )
            simulator.execute(
                """INSERT INTO procurement.purchase_order_lines
                    VALUES (%s, %s, 1, 'Lemons', 'kg', 2.5, 1.1000, %s, %s)""",
                [number, number, when, when],
            )
            simulator.execute(
                """INSERT INTO workforce.employees
                    VALUES (%s, 'EDI', 'A', 'B', NULL, 'kitchen', %s, NULL, %s, %s)""",
                [UUID(int=number), date(2026, 1, 1), START, START],
            )
            simulator.execute(
                "INSERT INTO loyalty.members (member_no, tier) VALUES (%s, 'bronze')", [number]
            )
        yield simulator


@pytest.fixture
def service(
    database: psycopg.Connection[Any], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setenv("SOURCE_DBS_HOST", "127.0.0.1")
    monkeypatch.setenv("PROCUREMENT_API_KEY", "key")
    monkeypatch.setenv("LOYALTY_API_KEY", "key")
    monkeypatch.setenv("WORKFORCE_CLIENT_ID", "acme")
    monkeypatch.setenv("WORKFORCE_CLIENT_SECRET", "secret")
    assert os.environ["VENDORS_READER_PASSWORD"]
    with TestClient(make_app(trouble=Trouble(errors=0, slow=0, limit=10_000))) as client:
        yield client


def test_orders_can_be_read_in_order_with_everything_inside(service: TestClient) -> None:
    found: list[dict[str, Any]] = []
    while True:
        after = found[-1]["id"] if found else 0
        page = service.get(
            "/procurement/api/purchase_orders", headers=KEY, params={"id[gt]": after}
        ).json()
        found += page
        if len(page) < 50:
            break
    assert [order["id"] for order in found] == list(range(1, 121))
    line = found[0]["order-lines"][0]
    assert (line["quantity"], line["unit-price"]) == ("2.500", "1.1000")  # exact, as text


def test_a_delivery_makes_its_order_count_as_changed(
    service: TestClient, database: psycopg.Connection[Any]
) -> None:
    since = datetime(2026, 6, 1, tzinfo=UTC)
    params = {"updated-at[gt_or_eq]": since.isoformat()}
    url = "/procurement/api/purchase_orders"
    assert service.get(url, headers=KEY, params=params).json() == []
    database.execute(
        "INSERT INTO procurement.deliveries VALUES (1, 7, 2.5, '2026-06-02', %s, %s)",
        [since, since],
    )
    (order,) = service.get(url, headers=KEY, params=params).json()
    assert order["id"] == 7
    assert order["order-lines"][0]["receipts"][0]["delivered-on"] == "2026-06-02"


def test_staff_pages_miss_nobody_even_with_equal_times(service: TestClient) -> None:
    token = service.post("/workforce/oauth/token", data=CLIENT).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    found, cursor = [], None
    while True:
        params = {"limit": "50", **({"cursor": cursor} if cursor else {})}
        page = service.get("/workforce/v1/employees", headers=headers, params=params).json()
        found += [row["employeeId"] for row in page["data"]]
        if not (cursor := page["nextCursor"]):
            break
    assert len(found) == len(set(found)) == 120


def test_tokens_expire(service: TestClient) -> None:
    now = [0.0]
    client = TestClient(
        make_app(trouble=Trouble(errors=0, slow=0), tokens=Tokens(clock=lambda: now[0]))
    )
    assert (
        client.post("/workforce/oauth/token", data={**CLIENT, "client_id": "x"}).status_code == 401
    )
    token = client.post("/workforce/oauth/token", data=CLIENT).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/workforce/v1/shifts", headers=headers).status_code == 200
    now[0] = TOKEN_SECONDS + 1
    assert client.get("/workforce/v1/shifts", headers=headers).status_code == 401


def test_loyalty_pages_say_how_many_there_are(service: TestClient) -> None:
    page = service.get(
        "/loyalty/members", headers=APP_KEY, params={"page": 3, "page_size": 50}
    ).json()
    assert (page["total"], len(page["results"])) == (120, 20)
