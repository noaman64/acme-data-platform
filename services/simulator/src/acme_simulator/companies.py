"""Two outside companies the hotels use: one for purchasing, one for staff rotas.

They have their own calendar and random numbers, separate from the guests' world, so
changing anything here never changes a booking or a stay.
"""

import heapq
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import count
from random import Random
from typing import Any
from uuid import UUID

from acme_reference import Hotel, Reference, Supplier

from acme_simulator import settings
from acme_simulator.changes import Change
from acme_simulator.people import FIRST_NAMES, LAST_NAMES, make_id
from acme_simulator.world import DAY, moment

# What each supplier sells: the item, its unit, a price in the supplier's currency, and how
# many a hotel of 100 rooms buys each time.
CATALOGUE = {
    "SUP001": (
        ("Potatoes", "kg", 0.95, 60),
        ("Salad leaves", "kg", 6.40, 9),
        ("Lemons", "kg", 2.30, 8),
    ),
    "SUP002": (
        ("Rib-eye steak", "kg", 24.50, 14),
        ("Cod fillet", "kg", 15.80, 16),
        ("Beef mince", "kg", 7.90, 18),
    ),
    "SUP003": (
        ("Milk", "litre", 0.92, 90),
        ("Butter", "kg", 7.10, 10),
        ("Bread rolls", "each", 0.28, 260),
    ),
    "SUP004": (("Olive oil", "litre", 8.70, 12), ("Olives", "kg", 6.20, 6)),
    "SUP005": (("Bitter", "keg", 104.00, 3), ("Lager", "keg", 118.00, 4)),
    "SUP006": (("House red", "bottle", 5.60, 48), ("House white", "bottle", 5.20, 54)),
    "SUP007": (("Coffee beans", "kg", 13.40, 11), ("Decaf beans", "kg", 14.90, 2)),
    "SUP008": (("Cola", "case", 9.80, 9), ("Tonic water", "case", 11.20, 8)),
}
# Which days each hotel orders on. Fresh food is ordered three times a week.
ORDER_DAYS = {"SUP001": (0, 2, 4), "SUP002": (0, 2, 4), "SUP003": (0, 3)}

# Staff for every 100 rooms, the hour a shift starts, its length, and the pay per hour.
DEPARTMENTS = {
    "front desk": (9, (7, 15, 23), 8, 13.10),
    "housekeeping": (20, (8,), 6, 12.60),
    "kitchen": (13, (7, 14), 8, 14.20),
    "restaurant": (17, (7, 16), 7, 12.70),
}
ROTA_DAYS_AHEAD = 7


@dataclass(slots=True)
class Employee:
    employee_id: UUID
    hotel: str
    department: str
    hourly_rate: Decimal
    days_off: tuple[int, int]
    left_on: date | None = None


class Companies:
    def __init__(self, reference: Reference) -> None:
        self._hotels = reference.hotels
        self._suppliers = reference.suppliers
        self._next_day = settings.OPENING
        self._staff: dict[str, list[Employee]] = {hotel.code: [] for hotel in reference.hotels}
        self._numbers = {
            name: count(start)
            for name, start in (
                ("order", 7001),
                ("order_line", 1),
                ("delivery", 1),
                ("invoice", 1),
                ("invoice_line", 1),
            )
        }
        self._waiting: list[tuple[datetime, int, Change]] = []
        self._count = 0

    def changes(self, until: datetime) -> Iterator[tuple[datetime, Change]]:
        """Every change since the last call, up to the given time, oldest first."""
        while (start := moment(self._next_day, 0)) < until:
            yield from self._take(start)
            self._plan_day(self._next_day)
            self._next_day += DAY
        yield from self._take(until)

    def _take(self, until: datetime) -> Iterator[tuple[datetime, Change]]:
        while self._waiting and self._waiting[0][0] < until:
            when, _, change = heapq.heappop(self._waiting)
            yield when, change

    def _add(self, when: datetime, change: Change) -> None:
        self._count += 1
        heapq.heappush(self._waiting, (when, self._count, change))

    def _plan_day(self, day: date) -> None:
        if day == settings.OPENING:
            for supplier in self._suppliers:
                self._add(moment(day, 6), insert("procurement.suppliers", **describe(supplier)))
        for hotel in self._hotels:
            rng = Random(f"{settings.SEED}/companies/{hotel.code}/{day}")
            for supplier in self._suppliers:
                if day.weekday() in ORDER_DAYS.get(supplier.code, (1,)):
                    self._plan_order(rng, hotel, supplier, day)
            self._plan_staff(rng, hotel, day)
            # The first rota covers the opening week. After that, one new day at a time.
            first = day if day == settings.OPENING else day + ROTA_DAYS_AHEAD * DAY
            rota_day = first
            while rota_day <= day + ROTA_DAYS_AHEAD * DAY:
                self._plan_rota(rng, hotel, day, rota_day)
                rota_day += DAY

    # Purchasing

    def _plan_order(self, rng: Random, hotel: Hotel, supplier: Supplier, day: date) -> None:
        order_id = next(self._numbers["order"])
        ordered = moment(day, rng.uniform(8, 11))
        season = settings.OCCUPANCY[day.month - 1] / max(settings.OCCUPANCY)
        rise = (1 + settings.PRICE_RISE_PER_YEAR) ** ((day - settings.OPENING).days / 365)
        order = {
            "order_id": order_id,
            "supplier_code": supplier.code,
            "hotel_code": hotel.code,
            "status": "issued",
            "ordered_on": day,
        }
        self._add(ordered, insert("procurement.purchase_orders", **order))
        lines = []
        for number, (item, unit, price, usual) in enumerate(CATALOGUE[supplier.code], 1):
            quantity = usual * hotel.total_rooms / 100 * season * rng.uniform(0.85, 1.15)
            line = {
                "order_line_id": next(self._numbers["order_line"]),
                "order_id": order_id,
                "line_no": number,
                "item": item,
                "unit": unit,
                "quantity": Decimal(max(1, round(quantity))),
                "unit_price": Decimal(f"{price * rise * rng.uniform(0.97, 1.03):.4f}"),
            }
            lines.append(line)
            self._add(ordered, insert("procurement.purchase_order_lines", **line))
        if rng.random() < settings.ORDER_CANCELLED:
            cancelled = update("procurement.purchase_orders", order_id, status="cancelled")
            self._add(ordered + timedelta(hours=rng.uniform(1, 6)), cancelled)
            return
        self._plan_delivery(rng, supplier, day, order_id, lines)

    def _plan_delivery(
        self, rng: Random, supplier: Supplier, day: date, order_id: int, lines: list[dict[str, Any]]
    ) -> None:
        arrives = day + (1 if supplier.category == "food" else rng.randint(1, 3)) * DAY
        delivered = moment(arrives, rng.uniform(6, 11))
        invoiced_on = arrives + rng.randint(0, 5) * DAY
        invoiced = moment(invoiced_on, rng.uniform(13, 17))
        invoice_id = next(self._numbers["invoice"])
        total = Decimal(0)
        invoice_lines = []
        for line in lines:
            received = line["quantity"]
            if rng.random() < settings.DELIVERED_SHORT:
                received = Decimal(max(1, int(received * Decimal("0.8"))))
            delivery = {
                "delivery_id": next(self._numbers["delivery"]),
                "order_line_id": line["order_line_id"],
                "quantity": received,
                "delivered_on": arrives,
            }
            self._add(delivered, insert("procurement.deliveries", **delivery))
            price = line["unit_price"]
            if rng.random() < settings.OVERCHARGED:
                price = (price * Decimal("1.08")).quantize(Decimal("0.0001"))
            amount = (received * price).quantize(Decimal("0.01"))
            total += amount
            invoice_lines.append(
                {
                    "invoice_line_id": next(self._numbers["invoice_line"]),
                    "invoice_id": invoice_id,
                    "order_line_id": line["order_line_id"],
                    "quantity": received,
                    "unit_price": price,
                    "amount": amount,
                }
            )
        received_order = update("procurement.purchase_orders", order_id, status="received")
        self._add(delivered, received_order)
        invoice = {
            "invoice_id": invoice_id,
            "invoice_number": f"{supplier.code[3:]}-{invoiced_on:%y%m}-{invoice_id:06d}",
            "order_id": order_id,
            "status": "received",
            "currency": supplier.currency,
            "invoiced_on": invoiced_on,
            "total_amount": total,
        }
        self._add(invoiced, insert("procurement.invoices", **invoice))
        for line in invoice_lines:
            self._add(invoiced, insert("procurement.invoice_lines", **line))
        overcharged = any(
            theirs["unit_price"] != ours["unit_price"]
            for theirs, ours in zip(invoice_lines, lines, strict=True)
        )
        steps = [("disputed", 2)] if overcharged else []
        steps += [("approved", 12 if overcharged else rng.randint(1, 4)), ("paid", 30)]
        for status, days in steps:
            when = moment(invoiced_on + days * DAY, rng.uniform(9, 17))
            self._add(when, update("procurement.invoices", invoice_id, status=status))

    # Staff rotas

    def _plan_staff(self, rng: Random, hotel: Hotel, day: date) -> None:
        staff = self._staff[hotel.code]
        if day == settings.OPENING:
            for department, (usual, *_) in DEPARTMENTS.items():
                for _ in range(max(3, round(usual * hotel.total_rooms / 100))):
                    self._hire(rng, hotel, department, day)
            return
        # The yearly rise comes first, because new staff already start on the new rate.
        if (day.month, day.day) == (4, 1):
            for employee in staff:
                employee.hourly_rate = round(employee.hourly_rate * Decimal("1.05"), 2)
                self._add(moment(day, 0.5), pay_rate(employee, day))
        for employee in list(staff):
            if rng.random() < settings.LEAVES_JOB_PER_DAY:
                # Their last shifts are already on the rota, so they work out the week.
                employee.left_on = day + ROTA_DAYS_AHEAD * DAY
                staff.remove(employee)
                left = update("workforce.employees", employee.employee_id, left_on=employee.left_on)
                self._add(moment(day, rng.uniform(9, 17)), left)
                self._hire(rng, hotel, employee.department, day)

    def _hire(self, rng: Random, hotel: Hotel, department: str, day: date) -> None:
        rate = DEPARTMENTS[department][3] * rng.uniform(0.98, 1.25)
        rise = Decimal("1.05") ** sum(
            1 for year in range(2025, day.year + 1) if date(year, 4, 1) <= day
        )
        employee = Employee(
            employee_id=make_id(rng),
            hotel=hotel.code,
            department=department,
            hourly_rate=round(Decimal(f"{rate:.4f}") * rise, 2),
            days_off=(first := rng.randint(0, 6), (first + 1) % 7),
        )
        self._staff[hotel.code].append(employee)
        first_name, last_name = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        address = f"{first_name}.{last_name}{rng.randint(10, 999)}".lower().replace("'", "")
        details = {
            "employee_id": employee.employee_id,
            "hotel_code": hotel.code,
            "first_name": first_name,
            "last_name": last_name,
            "email": f"{address}@example.com",
            "department": department,
            "started_on": day,
            "left_on": None,
        }
        when = moment(day, 6 if day == settings.OPENING else rng.uniform(9, 17))
        self._add(when, insert("workforce.employees", **details))
        self._add(when, pay_rate(employee, day))

    def _plan_rota(self, rng: Random, hotel: Hotel, today: date, day: date) -> None:
        published = moment(today, 18 if today != settings.OPENING else 6.5)
        for number, employee in enumerate(self._staff[hotel.code]):
            if day.weekday() in employee.days_off or rng.random() < 0.12:
                continue
            _, starts, hours, _ = DEPARTMENTS[employee.department]
            start = moment(day, starts[number % len(starts)])
            end = start + timedelta(hours=hours)
            if start < published:
                continue
            shift_id = make_id(rng)
            shift = {
                "shift_id": shift_id,
                "employee_id": employee.employee_id,
                "hotel_code": hotel.code,
                "starts_at": start,
                "ends_at": end,
            }
            self._add(published, insert("workforce.shifts", **shift))
            if rng.random() < settings.MISSES_SHIFT:
                continue
            clocked_in = start + timedelta(minutes=round(rng.gauss(-2, 5)))
            clocked_out = end + timedelta(minutes=round(rng.gauss(4, 9)))
            clock_in_id = make_id(rng)
            clock_in = {
                "clock_in_id": clock_in_id,
                "shift_id": shift_id,
                "clocked_in_at": clocked_in,
                "clocked_out_at": None,
            }
            self._add(clocked_in, insert("workforce.clock_ins", **clock_in))
            if rng.random() >= settings.FORGETS_TO_CLOCK_OUT:
                out = update("workforce.clock_ins", clock_in_id, clocked_out_at=clocked_out)
                self._add(clocked_out, out)


def describe(supplier: Supplier) -> dict[str, Any]:
    return {
        "supplier_code": supplier.code,
        "name": supplier.name,
        "category": supplier.category,
        "currency": supplier.currency,
    }


def pay_rate(employee: Employee, day: date) -> Change:
    key = (employee.employee_id, day)
    values = {"employee_id": key[0], "valid_from": day, "hourly_rate": employee.hourly_rate}
    return Change("vendors", "workforce.pay_rates", "insert", key, values)


def insert(table: str, **values: Any) -> Change:
    return Change("vendors", table, "insert", (next(iter(values.values())),), values)


def update(table: str, key: int | UUID, **values: Any) -> Change:
    return Change("vendors", table, "update", (key,), values)
