"""Three outside companies' web services. Each one is mostly a list of settings here, so
adding another is cheap: how to sign in, how to page, and what a record must look like."""

import logging
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from acme_ingestion.core import paging
from acme_ingestion.core.checking import check_records
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.paging import Ask, Record
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.sign_in import ClientCredentials, KeyInHeader
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import Window

log = logging.getLogger(__name__)

# A change is given its time just before it can be seen, so read a little of the last window.
OVERLAP = timedelta(minutes=15)
MAX_REJECTED_SHARE = 0.02


def hyphenated(name: str) -> str:
    return name.replace("_", "-")


class Purchasing(BaseModel):
    model_config = ConfigDict(extra="allow", alias_generator=hyphenated)


class Staff(BaseModel):
    model_config = ConfigDict(extra="allow", alias_generator=to_camel)


class App(BaseModel):
    model_config = ConfigDict(extra="allow")


class Supplier(Purchasing):
    supplier_code: str
    name: str
    currency: str


class OrderLine(Purchasing):
    order_line_id: int
    item: str
    quantity: Decimal
    unit_price: Decimal
    receipts: list[dict[str, object]]


class PurchaseOrder(Purchasing):
    id: int
    supplier_code: str
    hotel_code: str
    status: str
    ordered_on: date
    updated_at: datetime
    order_lines: list[OrderLine]


class InvoiceLine(Purchasing):
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class Invoice(Purchasing):
    id: int
    invoice_number: str
    order_id: int
    status: str
    currency: str
    invoiced_on: date
    total_amount: Decimal
    updated_at: datetime
    invoice_lines: list[InvoiceLine]


class Employee(Staff):
    employee_id: str
    hotel_code: str
    department: str
    started_on: date
    left_on: date | None
    updated_at: datetime


class PayRate(Staff):
    employee_id: str
    valid_from: date
    hourly_rate: Decimal
    updated_at: datetime


class Shift(Staff):
    shift_id: str
    employee_id: str
    hotel_code: str
    starts_at: datetime
    ends_at: datetime
    updated_at: datetime


class ClockIn(Staff):
    clock_in_id: str
    shift_id: str
    clocked_in_at: datetime
    clocked_out_at: datetime | None
    updated_at: datetime


class Member(App):
    member_no: str
    email: str | None
    tier: Literal["bronze", "silver", "gold"]
    marketing_consent: bool


class Points(App):
    points_id: int
    member_no: str
    points: int
    reason: str


@dataclass(frozen=True)
class Entity:
    path: str
    model: type[BaseModel]
    key: str  # what identifies a record


@dataclass(frozen=True)
class Company:
    entities: dict[str, Entity]
    sign_in: Callable[[str, str], httpx.Auth]
    read: Callable[[Ask, str], Iterator[Record]]
    # The filters for "changed since" and "changed before". Without them, read it all.
    changed: tuple[str, str] | None = None
    # Lists that are always read whole, even if the company has filters.
    whole: frozenset[str] = frozenset()

    def is_whole(self, entity: str) -> bool:
        return self.changed is None or entity in self.whole


COMPANIES = {
    "procurement": Company(
        entities={
            "suppliers": Entity("/procurement/api/suppliers", Supplier, "supplier-code"),
            "purchase_orders": Entity("/procurement/api/purchase_orders", PurchaseOrder, "id"),
            "invoices": Entity("/procurement/api/invoices", Invoice, "id"),
        },
        sign_in=lambda login, secret: KeyInHeader("X-Api-Key", secret),
        read=lambda ask, key: paging.by_last_id(ask, key=key, parameter="id[gt]", size=50),
        changed=("updated-at[gt_or_eq]", "updated-at[lt]"),
        whole=frozenset({"suppliers"}),  # there are only a few
    ),
    "workforce": Company(
        entities={
            "employees": Entity("/workforce/v1/employees", Employee, "employeeId"),
            "pay_rates": Entity("/workforce/v1/payRates", PayRate, "employeeId"),
            "shifts": Entity("/workforce/v1/shifts", Shift, "shiftId"),
            "clock_ins": Entity("/workforce/v1/clockIns", ClockIn, "clockInId"),
        },
        sign_in=lambda login, secret: ClientCredentials("/workforce/oauth/token", login, secret),
        read=lambda ask, key: paging.by_cursor(ask, records="data", cursor="nextCursor"),
        changed=("updatedSince", "updatedBefore"),
    ),
    "loyalty": Company(
        entities={
            "members": Entity("/loyalty/members", Member, "member_no"),
            "points": Entity("/loyalty/points", Points, "points_id"),
        },
        sign_in=lambda login, secret: KeyInHeader("Authorization", f"Api-Key {secret}"),
        read=lambda ask, key: paging.by_page_number(ask, key=key, size=1000),
    ),
}


def ask_for(client: WebClient, path: str, filters: Mapping[str, str]) -> Ask:
    return lambda page: client.get(path, {**filters, **page}).json()


def extract(
    source: str, client: WebClient, writer: RawWriter, window: Window, run_id: str
) -> list[Manifest]:
    """Save what changed in the window, or everything if the company can't tell us."""
    company = COMPANIES[source]
    manifests = []
    for name, entity in company.entities.items():
        filters = {}
        if company.changed and not company.is_whole(name):
            since, before = company.changed
            filters = {
                since: (window.start - OVERLAP).isoformat(),
                before: window.end.isoformat(),
            }
        records = company.read(ask_for(client, entity.path, filters), entity.key)
        checked = check_records(records, entity.model)
        writer.write_rejected(source, name, window, run_id, checked.rejected)
        checked.require(MAX_REJECTED_SHARE)
        manifests.append(writer.write(source, name, window, run_id, checked.good))
    return manifests
