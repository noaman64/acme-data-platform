"""Calls web services, waiting and trying again when they fail."""

import logging
import random
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Self

import httpx

log = logging.getLogger(__name__)


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds the service asked us to wait. It can send a number or a date."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    if value.strip().isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


class WebClient:
    def __init__(
        self,
        base_url: str,
        *,
        attempts: int = 5,
        max_wait: float = 60.0,
        min_interval: float = 0.0,
        auth: httpx.Auth | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self._attempts = attempts
        self._max_wait = max_wait
        self._min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._last_call: float | None = None
        self._http = httpx.Client(
            base_url=base_url,
            # Without a time limit, a stuck connection would hang forever.
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={"User-Agent": "acme-data-platform"},
            transport=transport,
            auth=auth,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._http.close()

    def get(self, path: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        for attempt in range(1, self._attempts + 1):
            self._keep_to_limit()
            requested_wait: float | None = None
            failure: httpx.HTTPError
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as error:
                failure = error
                reason = type(error).__name__
            else:
                # Only the path is logged: the rest of the address could hold a key.
                log.info("web request", extra={"path": path, "http_status": response.status_code})
                if response.status_code != 429 and response.status_code < 500:
                    response.raise_for_status()
                    return response
                failure = httpx.HTTPStatusError(
                    f"{path} returned {response.status_code}",
                    request=response.request,
                    response=response,
                )
                reason = str(response.status_code)
                requested_wait = _retry_after(response)

            too_long = requested_wait is not None and requested_wait > self._max_wait
            if attempt == self._attempts or too_long:
                raise failure
            wait = self._wait_time(attempt) if requested_wait is None else requested_wait
            log.warning(
                "trying again",
                extra={"path": path, "reason": reason, "attempt": attempt, "wait_s": wait},
            )
            self._sleep(wait)
        raise AssertionError("unreachable")

    def _wait_time(self, attempt: int) -> float:
        """Up to 1s, 2s, 4s and so on. The randomness stops many clients retrying together."""
        limit: float = min(self._max_wait, 2.0 ** (attempt - 1))
        return random.uniform(limit / 2, limit)

    def _keep_to_limit(self) -> None:
        """Leave at least min_interval seconds between calls."""
        if self._last_call is not None:
            remaining = self._min_interval - (self._clock() - self._last_call)
            if remaining > 0:
                self._sleep(remaining)
        self._last_call = self._clock()
