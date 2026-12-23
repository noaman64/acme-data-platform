from collections.abc import Mapping
from typing import Any

import httpx
import pytest
from acme_ingestion.core import paging
from acme_ingestion.core.sign_in import ClientCredentials
from acme_ingestion.core.web_client import WebClient


class NumberedPages:
    """A list that changes while it is being read."""

    def __init__(self, count: int, delete_after: dict[int, int]) -> None:
        self.items = list(range(count))
        self.delete_after = delete_after  # after this many requests, delete this item
        self.requests = 0

    def __call__(self, page: Mapping[str, str]) -> Any:
        size, number = int(page["page_size"]), int(page["page"])
        results = self.items[(number - 1) * size : number * size]
        answer = {"total": len(self.items), "results": [{"id": item} for item in results]}
        self.requests += 1
        if self.requests in self.delete_after:
            self.items.remove(self.delete_after[self.requests])
        return answer


def read(pages: NumberedPages) -> list[int]:
    return [record["id"] for record in paging.by_page_number(pages, key="id", size=10)]


def test_starts_again_if_a_deleted_record_moves_the_others() -> None:
    # Deleting 3 after the first page moves 10 onto it, where it would never be seen.
    pages = NumberedPages(35, {1: 3})
    assert read(pages) == [item for item in range(35) if item != 3]


def test_a_steady_list_is_read_once() -> None:
    pages = NumberedPages(20, {})
    assert read(pages) == list(range(20))
    assert pages.requests == 3


def test_gives_up_on_a_list_that_never_settles() -> None:
    pages = NumberedPages(60, {number: number for number in range(1, 40)})
    with pytest.raises(paging.ListKeepsChangingError):
        read(pages)


def test_signs_in_again_when_the_token_runs_out() -> None:
    """The first sign-in also fails once, which should be tried again."""
    sign_ins = iter([503, 200, 200])
    tokens = iter(["first", "second"])
    asked: list[str] = []

    def service(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            status = next(sign_ins)
            return httpx.Response(
                status, json={"access_token": next(tokens)} if status == 200 else {}
            )
        asked.append(request.headers["Authorization"])
        expired = asked[-1] == "Bearer first" and len(asked) > 1
        return httpx.Response(401 if expired else 200, json=[])

    client = WebClient(
        "https://example.test",
        auth=ClientCredentials("/token", "me", "secret"),
        transport=httpx.MockTransport(service),
        sleep=lambda seconds: None,
    )
    with client:
        assert client.get("/list").status_code == 200
        assert client.get("/list").status_code == 200
    assert asked == ["Bearer first", "Bearer first", "Bearer second"]
