from collections.abc import Mapping
from random import Random
from typing import Any

import pytest
from acme_mock_apis.app import make_app
from acme_mock_apis.trouble import Trouble
from fastapi.testclient import TestClient


class NoData:
    def rows(self, query: str, values: Mapping[str, Any]) -> list[dict[str, Any]]:
        return []


@pytest.fixture(autouse=True)
def logins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROCUREMENT_API_KEY", "key")
    monkeypatch.setenv("LOYALTY_API_KEY", "key")


def client(trouble: Trouble) -> TestClient:
    return TestClient(make_app(NoData, trouble))


def ask(service: TestClient) -> int:
    answer = service.get("/procurement/api/suppliers", headers={"X-Api-Key": "key"})
    return int(answer.status_code)


def test_too_many_requests_are_told_when_to_come_back() -> None:
    now = [100.0]
    service = client(Trouble(errors=0, slow=0, limit=2, clock=lambda: now[0]))
    assert [ask(service) for _ in range(3)] == [200, 200, 429]
    answer = service.get("/procurement/api/suppliers", headers={"X-Api-Key": "key"})
    # Each company counts its own requests.
    assert service.get("/loyalty/nothing").status_code == 404
    now[0] += float(answer.headers["Retry-After"])
    assert ask(service) == 200


def test_errors_happen_as_often_as_asked() -> None:
    service = client(Trouble(errors=20, slow=0, limit=10_000, random=Random(1)))
    failed = sum(ask(service) == 503 for _ in range(500))
    assert 70 <= failed <= 130


def test_a_wrong_key_is_refused() -> None:
    service = client(Trouble(errors=0, slow=0))
    assert service.get("/procurement/api/suppliers").status_code == 401
    wrong = {"Authorization": "Api-Key wrong"}
    assert service.get("/loyalty/members", headers=wrong).status_code == 401
