"""Makes the services misbehave the way real ones do, so the pipelines have to cope."""

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from random import Random

from fastapi import Request, Response
from fastapi.responses import JSONResponse


@dataclass
class Trouble:
    # How many requests in every hundred go wrong.
    errors: float = field(default_factory=lambda: float(os.environ.get("ERROR_PERCENT", "2")))
    slow: float = field(default_factory=lambda: float(os.environ.get("SLOW_PERCENT", "1")))
    slow_seconds: float = 3.0
    # The most requests each company allows in ten seconds.
    limit: int = field(default_factory=lambda: int(os.environ.get("REQUEST_LIMIT", "100")))
    window: float = 10.0
    clock: Callable[[], float] = time.monotonic
    random: Random = field(default_factory=Random)
    _seen: dict[str, list[float]] = field(default_factory=dict)

    async def __call__(
        self, request: Request, answer: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        company = request.url.path.split("/")[1]
        if company == "health":
            return await answer(request)
        if wait := self._over_limit(company):
            return JSONResponse(
                {"error": "too many requests"}, 429, headers={"Retry-After": str(wait)}
            )
        if self.random.random() * 100 < self.errors:
            return JSONResponse({"error": "temporarily unavailable"}, 503)
        if self.random.random() * 100 < self.slow:
            await asyncio.sleep(self.slow_seconds)
        return await answer(request)

    def _over_limit(self, company: str) -> int:
        """How many seconds to wait, or 0 if this request is allowed."""
        now = self.clock()
        recent = [when for when in self._seen.get(company, []) if now - when < self.window]
        allowed = len(recent) < self.limit
        self._seen[company] = [*recent, now] if allowed else recent
        return 0 if allowed else max(1, round(self.window - (now - recent[0]) + 0.5))
