"""The loyalty app: a key, numbered pages, and no way to ask only for what changed."""

import os
import secrets
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException

from acme_mock_apis.data import Data

PAGE = 1000


def check_key(authorization: Annotated[str, Header()] = "") -> None:
    if not secrets.compare_digest(
        authorization.encode(), f"Api-Key {os.environ['LOYALTY_API_KEY']}".encode()
    ):
        raise HTTPException(401, "wrong or missing key")


def make_router(data: Callable[[], Data]) -> APIRouter:
    router = APIRouter(prefix="/loyalty", dependencies=[Depends(check_key)])

    def read(table: str, columns: str, key: str, page: int, page_size: int) -> dict[str, Any]:
        size = max(1, min(page_size, PAGE))
        found = data().rows(f"SELECT count(*) AS total FROM {table}", {})
        rows = data().rows(
            f"SELECT {columns} FROM {table} ORDER BY {key} LIMIT %(size)s OFFSET %(skip)s",
            {"size": size, "skip": max(0, page - 1) * size},
        )
        return {"page": page, "page_size": size, "total": found[0]["total"], "results": rows}

    @router.get("/members")
    def members(page: int = 1, page_size: int = PAGE) -> dict[str, Any]:
        columns = """member_no, email, phone, full_name, postcode, date_of_birth, tier,
            marketing_consent, consent_changed_at, created_at"""
        return read("loyalty.members", columns, "created_at, member_no", page, page_size)

    @router.get("/points")
    def points(page: int = 1, page_size: int = PAGE) -> dict[str, Any]:
        columns = "points_id, member_no, points, reason, reference, created_at"
        return read("loyalty.points", columns, "points_id", page, page_size)

    return router
