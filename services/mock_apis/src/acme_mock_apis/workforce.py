"""Staff rotas: sign in for a token that soon expires, namesLikeThis, and each page says
where the next one starts."""

import base64
import json
import os
import secrets
import time
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query

from acme_mock_apis.data import Data

TOKEN_SECONDS = 600
PAGE = 500
# Each list: its table, its own columns, and what identifies a row.
LISTS = {
    "employees": (
        "workforce.employees",
        "employee_id, hotel_code, first_name, last_name, email, department, started_on, left_on",
        "employee_id::text",
    ),
    "payRates": (
        "workforce.pay_rates",
        "employee_id, valid_from, hourly_rate",
        "employee_id::text || '/' || valid_from::text",
    ),
    "shifts": (
        "workforce.shifts",
        "shift_id, employee_id, hotel_code, starts_at, ends_at",
        "shift_id::text",
    ),
    "clockIns": (
        "workforce.clock_ins",
        "clock_in_id, shift_id, clocked_in_at, clocked_out_at",
        "clock_in_id::text",
    ),
}


class Tokens:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._expires: dict[str, float] = {}

    def create(self) -> str:
        now = self.clock()
        self._expires = {token: end for token, end in self._expires.items() if end > now}
        token = secrets.token_urlsafe(32)
        self._expires[token] = now + TOKEN_SECONDS
        return token

    def check(self, authorization: str) -> bool:
        return self._expires.get(authorization.removeprefix("Bearer "), 0) > self.clock()


def make_router(data: Callable[[], Data], tokens: Tokens) -> APIRouter:
    router = APIRouter(prefix="/workforce")

    def check_token(authorization: Annotated[str, Header()] = "") -> None:
        if not tokens.check(authorization):
            raise HTTPException(401, "wrong or expired token")

    @router.post("/oauth/token")
    def sign_in(
        grant_type: Annotated[str, Form()],
        client_id: Annotated[str, Form()],
        client_secret: Annotated[str, Form()],
    ) -> dict[str, Any]:
        if grant_type != "client_credentials":
            raise HTTPException(400, "unsupported grant_type")
        right_id = secrets.compare_digest(client_id, os.environ["WORKFORCE_CLIENT_ID"])
        secret = os.environ["WORKFORCE_CLIENT_SECRET"]
        if not (secrets.compare_digest(client_secret, secret) and right_id):
            raise HTTPException(401, "wrong client")
        return {
            "access_token": tokens.create(),
            "token_type": "Bearer",
            "expires_in": TOKEN_SECONDS,
        }

    @router.get("/v1/{name}", dependencies=[Depends(check_token)])
    def read(
        name: str,
        cursor: str | None = None,
        limit: int = PAGE,
        changed_from: Annotated[datetime | None, Query(alias="updatedSince")] = None,
        changed_until: Annotated[datetime | None, Query(alias="updatedBefore")] = None,
    ) -> dict[str, Any]:
        if name not in LISTS:
            raise HTTPException(404, "no such list")
        table, columns, key = LISTS[name]
        limit = max(1, min(limit, PAGE))
        place = open_cursor(cursor) if cursor else {"at": None, "key": None}
        # A place in the list, not a page number, so nothing is skipped if a row changes.
        rows = data().rows(
            f"""SELECT {columns}, created_at, updated_at, {key} AS row_key FROM {table}
                WHERE (%(at)s::timestamptz IS NULL
                        OR (updated_at, {key}) > (%(at)s::timestamptz, %(key)s::text))
                    AND (%(from)s::timestamptz IS NULL OR updated_at >= %(from)s::timestamptz)
                    AND (%(until)s::timestamptz IS NULL OR updated_at < %(until)s::timestamptz)
                ORDER BY updated_at, {key} LIMIT %(limit)s""",
            {**place, "from": changed_from, "until": changed_until, "limit": limit + 1},
        )
        more = len(rows) > limit
        rows = rows[:limit]
        last = rows[-1] if rows else None
        following = make_cursor(last["updated_at"], last["row_key"]) if more and last else None
        for row in rows:
            del row["row_key"]
        return {"data": [camel(row) for row in rows], "nextCursor": following}

    return router


def make_cursor(at: datetime, key: str) -> str:
    return base64.urlsafe_b64encode(
        json.dumps({"at": at.isoformat(), "key": key}).encode()
    ).decode()


def open_cursor(cursor: str) -> dict[str, str]:
    try:
        place = json.loads(base64.urlsafe_b64decode(cursor))
        return {"at": place["at"], "key": place["key"]}
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(400, "bad cursor") from error


def camel(row: dict[str, Any]) -> dict[str, Any]:
    def rename(name: str) -> str:
        first, *rest = name.split("_")
        return first + "".join(word.capitalize() for word in rest)

    return {rename(name): value for name, value in row.items()}
