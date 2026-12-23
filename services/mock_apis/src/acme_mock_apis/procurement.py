"""Purchasing, in the style of Coupa: a key in a header, names-with-hyphens, lists of at
most 50, and filters such as id[gt]=100 and updated-at[gt_or_eq]=2026-01-01T00:00:00Z.

Asking for id[gt] is safer than offset: if a record changes while someone is reading page
by page, every later record moves up one place, and offset would skip one.
"""

import os
import secrets
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from acme_mock_apis.data import Data, Row, nest

PAGE = 50
ORDERS = """SELECT order_id AS id, order_id, supplier_code, hotel_code, status, ordered_on,
        created_at, updated_at
    FROM procurement.purchase_orders"""
# An order counts as changed when anything inside it changes.
ORDER_CHANGED = """greatest(updated_at,
    (SELECT max(l.updated_at) FROM procurement.purchase_order_lines l
        WHERE l.order_id = purchase_orders.order_id),
    (SELECT max(d.updated_at) FROM procurement.deliveries d
        JOIN procurement.purchase_order_lines l USING (order_line_id)
        WHERE l.order_id = purchase_orders.order_id))"""
INVOICES = """SELECT invoice_id AS id, invoice_id, invoice_number, order_id, status, currency,
        invoiced_on, total_amount, created_at, updated_at
    FROM procurement.invoices"""


def check_key(x_api_key: Annotated[str, Header()] = "") -> None:
    if not secrets.compare_digest(x_api_key.encode(), os.environ["PROCUREMENT_API_KEY"].encode()):
        raise HTTPException(401, "wrong or missing key")


def make_router(data: Callable[[], Data]) -> APIRouter:
    router = APIRouter(prefix="/procurement/api", dependencies=[Depends(check_key)])

    def page(
        select: str,
        key: str,
        after: int,
        offset: int,
        limit: int,
        changed_from: datetime | None,
        changed_until: datetime | None,
        changed: str = "updated_at",
    ) -> list[Row]:
        wanted = [f"{key} > %(after)s"]
        if changed_from:
            wanted.append(f"{changed} >= %(changed_from)s")
        if changed_until:
            wanted.append(f"{changed} < %(changed_until)s")
        values = {
            "after": after,
            "offset": offset,
            "limit": min(limit, PAGE),
            "changed_from": changed_from,
            "changed_until": changed_until,
        }
        where = " AND ".join(wanted)
        query = f"{select} WHERE {where} ORDER BY {key} LIMIT %(limit)s OFFSET %(offset)s"
        return data().rows(query, values)

    From = Annotated[datetime | None, Query(alias="updated-at[gt_or_eq]")]
    Until = Annotated[datetime | None, Query(alias="updated-at[lt]")]
    After = Annotated[int, Query(alias="id[gt]")]

    @router.get("/suppliers")
    def suppliers() -> list[dict[str, Any]]:
        rows = data().rows("SELECT * FROM procurement.suppliers ORDER BY supplier_code", {})
        return [hyphenate(row) for row in rows]

    @router.get("/purchase_orders")
    def purchase_orders(
        after: After = 0,
        offset: int = 0,
        limit: int = PAGE,
        changed_from: From = None,
        changed_until: Until = None,
    ) -> list[dict[str, Any]]:
        orders = page(
            ORDERS, "order_id", after, offset, limit, changed_from, changed_until, ORDER_CHANGED
        )
        ids = {"ids": [order["order_id"] for order in orders]}
        lines = data().rows(
            """SELECT order_line_id AS id, order_line_id, order_id, line_no, item, unit, quantity,
                    unit_price
                FROM procurement.purchase_order_lines
                WHERE order_id = ANY(%(ids)s) ORDER BY line_no""",
            ids,
        )
        deliveries = data().rows(
            """SELECT delivery_id AS id, order_line_id, d.quantity, delivered_on
                FROM procurement.deliveries d
                JOIN procurement.purchase_order_lines USING (order_line_id)
                WHERE order_id = ANY(%(ids)s) ORDER BY delivery_id""",
            ids,
        )
        nest(lines, deliveries, "order_line_id", "receipts")
        nest(orders, lines, "order_id", "order_lines")
        return [hyphenate(order) for order in orders]

    @router.get("/invoices")
    def invoices(
        after: After = 0,
        offset: int = 0,
        limit: int = PAGE,
        changed_from: From = None,
        changed_until: Until = None,
    ) -> list[dict[str, Any]]:
        found = page(INVOICES, "invoice_id", after, offset, limit, changed_from, changed_until)
        lines = data().rows(
            """SELECT invoice_line_id AS id, invoice_id, order_line_id, quantity, unit_price, amount
                FROM procurement.invoice_lines
                WHERE invoice_id = ANY(%(ids)s) ORDER BY invoice_line_id""",
            {"ids": [invoice["invoice_id"] for invoice in found]},
        )
        nest(found, lines, "invoice_id", "invoice_lines")
        return [hyphenate(invoice) for invoice in found]

    return router


def hyphenate(value: Any) -> Any:
    if isinstance(value, dict):
        return {name.replace("_", "-"): hyphenate(inner) for name, inner in value.items()}
    if isinstance(value, list):
        return [hyphenate(inner) for inner in value]
    return value
