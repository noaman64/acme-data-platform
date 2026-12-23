"""The restaurant and bar tills, which send one CSV file per hotel per trading day.

A trading day includes sales made after midnight. Times are UK local time with no time
zone, and money is in whole pence, because that is how many real tills export them.
"""

import csv
import io
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from random import Random
from typing import Any

from acme_reference import Hotel, Outlet, Reference

from acme_simulator import settings
from acme_simulator.world import DAY, UK, Charged, Event, MovedRoom, Stay, moment

COLUMNS: tuple[str, ...] = (
    "outlet",
    "trading_day",
    "check_no",
    "line_no",
    "opened_at",
    "closed_at",
    "covers",
    "item_code",
    "item",
    "quantity",
    "amount_pence",
    "payment",
    "room_no",
    "loyalty_no",
)
# Item code, name and price in pence.
FOOD = (
    ("F101", "Soup of the day", 750),
    ("F102", "Smoked salmon", 1100),
    ("F201", "Fish and chips", 1850),
    ("F202", "Beef burger", 1750),
    ("F203", "Mushroom risotto", 1600),
    ("F204", "Rib-eye steak", 2950),
    ("F301", "Sticky toffee pudding", 850),
    ("F302", "Cheese board", 1150),
)
DRINK = (
    ("D101", "Pint of bitter", 560),
    ("D102", "Pint of lager", 590),
    ("D103", "Glass of house wine", 725),
    ("D104", "Gin and tonic", 980),
    ("D105", "Soft drink", 340),
    ("D106", "Coffee", 360),
)
# The tills send their files at 4am, once everyone has gone home.
SENT_AT = 28.0
LATE_BY = timedelta(days=2)


@dataclass(frozen=True, slots=True)
class TillFile:
    sent_at: datetime
    hotel: str
    name: str
    body: bytes


class Tills:
    """Remembers bills charged to rooms, because the front desk has them too."""

    def __init__(self, reference: Reference, keep_from: date) -> None:
        self._hotels = reference.hotels
        # Older bills are not kept, to save memory.
        self._keep_from = keep_from
        self._charged: defaultdict[tuple[str, date], list[tuple[datetime, str, Charged]]]
        self._charged = defaultdict(list)
        self._moved: dict[Stay, str] = {}

    def note(self, when: datetime, event: Event) -> None:
        match event:
            case MovedRoom(stay, room_no, _):
                self._moved[stay] = room_no
            case Charged(stay, day) if event.till_check and day >= self._keep_from:
                room_no = self._moved.get(stay, stay.room_no)
                self._charged[stay.booking.hotel, day].append((when, room_no, event))

    def files(self, start: datetime, end: datetime) -> Iterator[TillFile]:
        """Every file sent from start up to, but not including, end. Oldest first."""
        day = start.astimezone(UK).date() - LATE_BY - 2 * DAY
        found = []
        while moment(day, SENT_AT) < end:
            if day >= settings.OPENING:
                for hotel in self._hotels:
                    found += [f for f in self._sent(hotel, day) if start <= f.sent_at < end]
            day += DAY
        yield from sorted(found, key=lambda file: (file.sent_at, file.name))

    def forget_before(self, day: date) -> None:
        self._keep_from = day
        for key in [key for key in self._charged if key[1] < day]:
            del self._charged[key]

    def _sent(self, hotel: Hotel, day: date) -> list[TillFile]:
        rng = Random(f"{settings.SEED}/tills/{hotel.code}/{day}")
        is_late = rng.random() < settings.TILL_FILE_LATE
        sent_twice = rng.random() < settings.TILL_FILE_SENT_TWICE
        sent_at = moment(day, SENT_AT) + (LATE_BY if is_late else timedelta())
        if day < self._keep_from:
            return []
        body = self._write(rng, hotel, day)
        name = f"{hotel.code}_{day:%Y%m%d}"
        files = [TillFile(sent_at, hotel.code, f"{name}.csv", body)]
        if sent_twice:
            again = sent_at + timedelta(hours=1)
            files.append(TillFile(again, hotel.code, f"{name}_resend.csv", body))
        return files

    def _write(self, rng: Random, hotel: Hotel, day: date) -> bytes:
        rows: list[dict[str, Any]] = []
        for outlet in hotel.outlets:
            for number in range(1, 1 + self._how_many(rng, outlet, day)):
                rows += self._other_bill(rng, outlet, day, number)
        for when, room_no, bill in self._charged[hotel.code, day]:
            rows += self._room_bill(rng, day, when, room_no, bill)
        columns = COLUMNS
        if day >= settings.NEW_TILLS_FROM:
            columns = (*COLUMNS, "tip_pence")
            # Its own random numbers, so that nothing else in the file changes.
            use_new_software(Random(f"{settings.SEED}/new-tills/{hotel.code}/{day}"), rows)
        text = io.StringIO()
        writer = csv.DictWriter(text, columns, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
        return text.getvalue().encode()

    def _how_many(self, rng: Random, outlet: Outlet, day: date) -> int:
        """Bills paid at the till, not charged to a room."""
        usual = settings.TILL_BILLS[outlet.kind] * settings.WEEKDAY[day.weekday()]
        if outlet.outdoor_seating and 5 <= day.month <= 9:
            usual *= 1.3
        return max(1, round(rng.gauss(usual, usual / 8)))

    def _other_bill(
        self, rng: Random, outlet: Outlet, day: date, number: int
    ) -> Iterator[dict[str, Any]]:
        restaurant = outlet.kind == "restaurant"
        opened = moment(day, rng.uniform(12, 21) if restaurant else rng.uniform(15, 25))
        covers = rng.choices((1, 2, 3, 4), (20, 50, 15, 15))[0]
        lines = []
        for _ in range(covers * (2 if restaurant else 1)):
            code, item, price = rng.choice(FOOD if restaurant and rng.random() < 0.7 else DRINK)
            quantity = rng.choices((1, 2), (85, 15))[0]
            lines.append((code, item, quantity, quantity * price))
        if rng.random() < settings.NEGATIVE_QUANTITY * 10:
            # An item taken off the bill, such as a cold meal.
            code, item, quantity, pence = lines[-1]
            lines.append((code, item, -quantity, -pence))
        if rng.random() < settings.UNKNOWN_CODE:
            lines[0] = ("X999", *lines[0][1:])
        stayed = timedelta(minutes=rng.uniform(40, 110) if restaurant else rng.uniform(5, 60))
        yield from write_lines(
            lines,
            outlet=outlet.code,
            trading_day=day,
            check_no=number,
            opened_at=local(opened),
            closed_at=local(min(opened + stayed, moment(day, 26))),
            covers=covers,
            payment=rng.choices(("card", "cash"), (88, 12))[0],
            room_no="",
            loyalty_no="",
        )

    def _room_bill(
        self, rng: Random, day: date, when: datetime, room_no: str, bill: Charged
    ) -> Iterator[dict[str, Any]]:
        assert bill.till_check is not None
        prefix, number = bill.till_check.rsplit("-", 1)
        outlet = prefix.rsplit("-", 1)[0]
        restaurant = "-R" in outlet
        # The front desk already has the total, so the items must add up to exactly that.
        left = int(bill.amount * 100)
        lines = []
        while affordable := [i for i in (FOOD if restaurant else DRINK) if i[2] <= left]:
            code, item, price = rng.choice(affordable)
            lines.append((code, item, 1, price))
            left -= price
        if left:
            lines.append(("OPEN", "Open item", 1, left))
        member = bill.stay.booking.person.member_no
        yield from write_lines(
            lines,
            outlet=outlet,
            trading_day=day,
            check_no=number,
            opened_at=local(when - timedelta(minutes=rng.uniform(5, 25))),
            closed_at=local(when),
            covers=bill.quantity,
            payment="room",
            room_no=room_no,
            loyalty_no=member if member and rng.random() < 0.5 else "",
        )


def use_new_software(rng: Random, rows: list[dict[str, Any]]) -> None:
    """Add tips, on a bill's first line only. Break a few lines of bills not charged to rooms."""
    for row in rows:
        tipped = row["line_no"] == 1 and row["payment"] == "card" and rng.random() < settings.TIPS
        row["tip_pence"] = rng.choice((200, 300, 500, 1000)) if tipped else 0
        if row["payment"] != "room" and rng.random() < settings.LOSES_COVERS:
            row["covers"] = ""


def write_lines(lines: list[tuple[str, str, int, int]], **bill: Any) -> Iterator[dict[str, Any]]:
    for number, (code, item, quantity, pence) in enumerate(lines, 1):
        yield {
            **bill,
            "line_no": number,
            "item_code": code,
            "item": item,
            "quantity": quantity,
            "amount_pence": pence,
        }


def local(when: datetime) -> str:
    """UK time with no time zone. In October, one hour happens twice and looks the same."""
    return f"{when.astimezone(UK):%Y-%m-%d %H:%M:%S}"
