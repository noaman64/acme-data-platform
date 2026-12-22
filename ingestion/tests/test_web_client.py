from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from acme_ingestion.core.web_client import WebClient

Reply = httpx.Response | Exception


def make_client(
    replies: list[Reply], waits: list[float], attempts: int = 5, min_interval: float = 0.0
) -> WebClient:
    """A client that gets these replies in order, and records waits instead of waiting."""
    queue = iter(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        reply = next(queue)
        if isinstance(reply, Exception):
            raise reply
        return reply

    clock: Callable[[], float] = lambda: 0.0  # noqa: E731
    return WebClient(
        "https://example.test",
        attempts=attempts,
        min_interval=min_interval,
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        clock=clock,
    )


def test_tries_again_after_errors_and_waits_longer_each_time() -> None:
    waits: list[float] = []
    replies: list[Reply] = [
        httpx.Response(500),
        httpx.ConnectError("dropped"),
        httpx.Response(503),
        httpx.Response(200, json={"ok": True}),
    ]
    assert make_client(replies, waits).get("/rates").json() == {"ok": True}
    assert 0.5 <= waits[0] <= 1 <= waits[1] <= 2 <= waits[2] <= 4


def test_waits_as_long_as_the_service_asks() -> None:
    waits: list[float] = []
    replies: list[Reply] = [httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200)]
    make_client(replies, waits).get("/rates")
    assert waits == [7.0]


def test_understands_a_date_to_wait_until() -> None:
    waits: list[float] = []
    when = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    replies: list[Reply] = [httpx.Response(429, headers={"Retry-After": when}), httpx.Response(200)]
    make_client(replies, waits).get("/rates")
    assert 25 < waits[0] <= 30


def test_gives_up_if_asked_to_wait_too_long() -> None:
    waits: list[float] = []
    with pytest.raises(httpx.HTTPStatusError):
        make_client([httpx.Response(429, headers={"Retry-After": "9999"})], waits).get("/rates")
    assert waits == []


def test_gives_up_after_the_last_attempt() -> None:
    waits: list[float] = []
    with pytest.raises(httpx.HTTPStatusError):
        make_client([httpx.Response(500), httpx.Response(500)], waits, attempts=2).get("/rates")
    assert len(waits) == 1


def test_does_not_repeat_a_request_that_is_wrong() -> None:
    waits: list[float] = []
    with pytest.raises(httpx.HTTPStatusError):
        make_client([httpx.Response(404)], waits).get("/wrong")
    assert waits == []


def test_leaves_a_gap_between_calls() -> None:
    waits: list[float] = []
    client = make_client([httpx.Response(200), httpx.Response(200)], waits, min_interval=2.0)
    client.get("/a")
    client.get("/b")
    assert waits == [2.0]
