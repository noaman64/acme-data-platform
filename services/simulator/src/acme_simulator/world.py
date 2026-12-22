"""What happens at the hotels, in time order, whichever system records it.

Each booking's whole story is worked out in advance, then split into events. So the world
for a given moment is always the same, however often the program stops and starts.
"""

import heapq
import math
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from random import Random
from zoneinfo import ZoneInfo

from acme_reference import Hotel, Outlet, Reference, load_bank_holidays

from acme_simulator import settings
from acme_simulator.people import Home, Person, make_email, make_home, make_person

UK = ZoneInfo("Europe/London")
DAY = timedelta(days=1)


@dataclass(slots=True, eq=False)
class Stay:
    """One room for one booking."""

    booking: "Booking"
    room_type: str
    nightly_price: Decimal
    room_no: str = ""


@dataclass(slots=True, eq=False)
class Booking:
    person: Person
    email: str
    hotel: str
    channel: str
    package: str
    arrival: date
    departure: date
    adults: int
    children: int
    group: str | None = None
    # What was first asked for, if it was changed later.
    first_departure: date | None = None
    pays_in_full: bool = True
    payment_fails: bool = False
    fee: Decimal = Decimal(0)
    stays: list[Stay] = field(default_factory=list)

    @property
    def nights(self) -> int:
        return (self.departure - self.arrival).days


@dataclass(frozen=True, slots=True)
class Booked:
    booking: Booking


@dataclass(frozen=True, slots=True)
class PaymentFailed:
    """The payment didn't go through, so the unpaid booking is removed."""

    booking: Booking


@dataclass(frozen=True, slots=True)
class BookingChanged:
    booking: Booking


@dataclass(frozen=True, slots=True)
class BookingCancelled:
    booking: Booking


@dataclass(frozen=True, slots=True)
class DidNotArrive:
    booking: Booking
    business_date: date


@dataclass(frozen=True, slots=True)
class CheckedIn:
    stay: Stay
    room_no: str
    new_home: Home | None


@dataclass(frozen=True, slots=True)
class MovedRoom:
    stay: Stay
    room_no: str
    business_date: date


@dataclass(frozen=True, slots=True)
class Charged:
    stay: Stay
    business_date: date
    code: str
    description: str
    quantity: int
    amount: Decimal
    till_check: str | None = None


@dataclass(frozen=True, slots=True)
class CheckedOut:
    stay: Stay


@dataclass(frozen=True, slots=True)
class ProfilesMerged:
    """The front desk noticed that someone has two guest records."""

    person: Person


@dataclass(frozen=True, slots=True)
class AskedToBeDeleted:
    person: Person


@dataclass(frozen=True, slots=True)
class DayClosed:
    """The night audit: the hotel's business date moves on."""

    hotel: str
    new_date: date


Event = (
    Booked
    | PaymentFailed
    | BookingChanged
    | BookingCancelled
    | DidNotArrive
    | CheckedIn
    | MovedRoom
    | Charged
    | CheckedOut
    | ProfilesMerged
    | AskedToBeDeleted
    | DayClosed
)


def moment(day: date, hour: float) -> datetime:
    """A UK local time as UTC. Hours past 24 are the early hours of the next day."""
    extra, hour = divmod(hour, 24)
    seconds = int(hour * 3600)
    clock = time(seconds // 3600, seconds // 60 % 60, seconds % 60, tzinfo=UK)
    return datetime.combine(day + extra * DAY, clock).astimezone(UTC)


class World:
    def __init__(self, reference: Reference) -> None:
        self._hotels = reference.hotels
        self._holidays = {h.code: load_bank_holidays(h.region) for h in reference.hotels}
        # For each hotel and room type, when each room is next free.
        self._rooms = {h.code: number_rooms(h) for h in reference.hotels}
        self._people: list[Person] = []
        self._next_day = settings.OPENING
        self._groups = 0
        self._checks: Counter[str] = Counter()
        self._waiting: list[tuple[datetime, int, Event]] = []
        self._count = 0

    def events(self, until: datetime) -> Iterator[tuple[datetime, Event]]:
        """Everything that happens before the given time, oldest first.

        Call it again with a later time to carry on. It plans only as far ahead as it
        must, so carrying on gives the same world as asking for everything at once.
        """
        while True:
            # Arrivals planned from here on can't cause anything before this.
            settled = moment(self._next_day - timedelta(days=settings.MAX_LEAD_DAYS), 0)
            if settled >= until:
                break
            yield from self._take(settled)
            for hotel in self._hotels:
                self._plan_day(hotel, self._next_day)
            self._next_day += DAY
        yield from self._take(until)

    def _take(self, until: datetime) -> Iterator[tuple[datetime, Event]]:
        while self._waiting and self._waiting[0][0] < until:
            when, _, event = heapq.heappop(self._waiting)
            yield when, event

    def _add(self, when: datetime, event: Event) -> None:
        # The count keeps events at the same moment in a fixed order.
        self._count += 1
        heapq.heappush(self._waiting, (when, self._count, event))

    def _plan_day(self, hotel: Hotel, day: date) -> None:
        """Work out everyone due to arrive at a hotel on one day."""
        rng = Random(f"{settings.SEED}/{hotel.code}/{day}")
        self._add(moment(day, 26.5), DayClosed(hotel.code, day + DAY))

        average_nights = sum(n * share for n, share in settings.NIGHTS.items())
        wanted = hotel.total_rooms * self._demand(hotel, day) / average_nights
        # Some of these will cancel, not arrive or fail to pay, so start with more.
        parties = max(0, round(rng.gauss(wanted * 1.19, math.sqrt(wanted))))
        for _ in range(parties):
            self._plan_booking(rng, hotel, day)
        if rng.random() < settings.GROUP_PER_HOTEL_DAY:
            self._groups += 1
            nights = rng.choice((1, 2, 2, 3))
            lead = min(rng.randint(40, 200), settings.MAX_LEAD_DAYS)
            for _ in range(rng.randint(5, 12)):
                self._plan_booking(rng, hotel, day, f"GRP{self._groups:05d}", nights, lead)

    def _demand(self, hotel: Hotel, day: date) -> float:
        demand = settings.OCCUPANCY[day.month - 1] * settings.WEEKDAY[day.weekday()]
        # People travel on the day before a bank holiday as well as on the day.
        if {day, day + DAY} & self._holidays[hotel.code]:
            demand *= settings.BANK_HOLIDAY
        return min(demand, 1.0)

    def _price(self, hotel: Hotel, room_type: str, package: str, adults: int, day: date) -> Decimal:
        years = (day - settings.OPENING).days / 365
        price = (
            settings.ROOM_PRICE[room_type]
            * settings.HOTEL_PRICE[hotel.code]
            * (0.55 + 0.6 * self._demand(hotel, day))
            * (1 + settings.PRICE_RISE_PER_YEAR) ** years
        )
        return Decimal(round(price + settings.PACKAGE_PRICE[package] * adults))

    def _choose_person(self, rng: Random, arrival: date) -> Person:
        if self._people and rng.random() < settings.RETURNING_GUEST:
            for _ in range(5):
                person = rng.choice(self._people)
                if person.free_from <= arrival.toordinal():
                    return person
        person = make_person(rng, len(self._people) + 1, settings.LOYALTY_MEMBER)
        self._people.append(person)
        return person

    def _find_room(self, hotel: Hotel, room_type: str, start: date, end: date) -> str | None:
        """Take the first free room of a type, or return nothing if they are all full."""
        rooms = self._rooms[hotel.code][room_type]
        for number, free_from in rooms.items():
            if free_from <= start:
                rooms[number] = end
                return number
        return None

    def _plan_booking(
        self,
        rng: Random,
        hotel: Hotel,
        arrival: date,
        group: str | None = None,
        nights: int = 0,
        lead: int = -1,
    ) -> None:
        nights = nights or rng.choices(*split(settings.NIGHTS))[0]
        walk_in = group is None and rng.random() < settings.WALK_IN
        if walk_in:
            lead = 0
        elif lead < 0:
            # Half of bookings are made within about five weeks, with a long tail.
            lead = min(int(rng.lognormvariate(3.55, 1.15)), settings.MAX_LEAD_DAYS)
        person = self._choose_person(rng, arrival)
        departure = arrival + nights * DAY
        booking = Booking(
            person=person,
            email=self._choose_email(rng, person),
            hotel=hotel.code,
            channel="walk-in" if walk_in else rng.choices(("web", "app", "phone"), (62, 26, 12))[0],
            package=rng.choices(*split(settings.PACKAGE_SHARE))[0],
            arrival=arrival,
            departure=departure,
            adults=rng.choices((1, 2, 3), (27, 66, 7))[0],
            children=rng.choices((0, 1, 2), (86, 8, 6))[0],
            group=group,
            pays_in_full=rng.random() < 0.55,
        )
        types = rng.choices(
            list(hotel.rooms), list(hotel.rooms.values()), k=1 + (rng.random() < settings.TWO_ROOMS)
        )
        for room_type in types:
            price = self._price(hotel, room_type, booking.package, booking.adults, arrival)
            booking.stays.append(Stay(booking, room_type, price))

        if walk_in:
            booked_at = moment(arrival, rng.uniform(14, 21))
        else:
            booked_at = moment(arrival - lead * DAY, rng.uniform(7, 13 if lead == 0 else 23.5))
        if not walk_in and rng.random() < settings.PAYMENT_FAILS:
            booking.payment_fails = True
            self._add(booked_at, Booked(booking))
            self._add(booked_at + timedelta(minutes=60), PaymentFailed(booking))
            return

        due = moment(arrival, 15)
        if not walk_in and self._maybe_cancel(rng, booking, lead, booked_at, due):
            return
        if not walk_in and rng.random() < settings.NO_SHOW:
            booking.fee = sum((stay.nightly_price for stay in booking.stays), Decimal(0))
            self._add(booked_at, Booked(booking))
            self._add(moment(arrival, 26), DidNotArrive(booking, arrival))
            person.free_from = departure.toordinal()
            return

        # They will really come, so each stay needs a room. Drop any that are sold out.
        for stay in booking.stays:
            stay.room_no = self._find_room(hotel, stay.room_type, arrival, departure) or ""
        booking.stays = [stay for stay in booking.stays if stay.room_no]
        if not booking.stays:
            return
        person.free_from = departure.toordinal()
        if lead >= 3 and rng.random() < settings.CHANGES_BOOKING:
            booking.first_departure = departure + (DAY if nights == 1 else -DAY)
            self._add(between(rng, booked_at, due), BookingChanged(booking))
        self._add(booked_at, Booked(booking))
        self._plan_stay(rng, hotel, booking, booked_at)

    def _choose_email(self, rng: Random, person: Person) -> str:
        if rng.random() < settings.OPENS_SECOND_ACCOUNT:
            person.emails.append(make_email(rng, person))
        return rng.choice(person.emails)

    def _maybe_cancel(
        self, rng: Random, booking: Booking, lead: int, booked_at: datetime, due: datetime
    ) -> bool:
        chance = settings.CANCELS + settings.CANCELS_IF_FAR_AHEAD * min(lead, 180) / 180
        if rng.random() >= chance:
            return False
        cancelled_at = between(rng, booked_at, due)
        if due - cancelled_at < timedelta(days=2):  # too late to cancel for free
            booking.fee = sum((stay.nightly_price for stay in booking.stays), Decimal(0))
        self._add(booked_at, Booked(booking))
        self._add(cancelled_at, BookingCancelled(booking))
        return True

    def _plan_stay(self, rng: Random, hotel: Hotel, booking: Booking, booked_at: datetime) -> None:
        person, arrival, departure = booking.person, booking.arrival, booking.departure
        new_home = None
        if booking.channel != "walk-in" and rng.random() < settings.HAS_MOVED_HOUSE:
            new_home = person.home = make_home(rng)
        in_at = max(moment(arrival, rng.triangular(15, 22, 16.5)), booked_at + timedelta(minutes=5))
        out_at = moment(departure, rng.triangular(7, 11, 10))
        for number, stay in enumerate(booking.stays):
            arrived = in_at + timedelta(minutes=2 * number)
            left = out_at + timedelta(minutes=2 * number)
            self._add(arrived, CheckedIn(stay, stay.room_no, new_home if number == 0 else None))
            if booking.nights > 1 and rng.random() < settings.MOVES_ROOM:
                moved_on = arrival + rng.randint(1, booking.nights - 1) * DAY
                self._plan_room_move(rng, hotel, stay, moved_on)
            for night in range(booking.nights):
                self._plan_night(rng, hotel, stay, arrival + night * DAY, arrived)
            self._add(left, CheckedOut(stay))
        if rng.random() < settings.PROFILES_MERGED:
            self._add(out_at + timedelta(hours=rng.uniform(3, 72)), ProfilesMerged(person))
        if rng.random() < settings.ASKS_TO_BE_DELETED:
            self._add(out_at + timedelta(days=rng.uniform(5, 60)), AskedToBeDeleted(person))

    def _plan_room_move(self, rng: Random, hotel: Hotel, stay: Stay, day: date) -> None:
        room_no = self._find_room(hotel, stay.room_type, day, stay.booking.departure)
        if room_no:
            self._rooms[hotel.code][stay.room_type][stay.room_no] = day
            self._add(moment(day, rng.uniform(11, 14)), MovedRoom(stay, room_no, day))

    def _plan_night(
        self, rng: Random, hotel: Hotel, stay: Stay, day: date, arrived: datetime
    ) -> None:
        """One night's charges. Everything belongs to the day it began, even after midnight."""
        guests = stay.booking.adults + stay.booking.children
        ready = arrived + timedelta(minutes=30)
        dinner_included = stay.booking.package == "DBB"
        if rng.random() < settings.EATS_DINNER * (0.2 if dinner_included else 1):
            self._charge_meal(rng, hotel, stay, day, ready, "restaurant", guests, 31)
        if rng.random() < settings.DRINKS_AT_BAR:
            self._charge_meal(rng, hotel, stay, day, ready, "bar", stay.booking.adults, 14)
        self._add(
            moment(day, 26 + rng.uniform(0, 0.4)),
            Charged(stay, day, "RM", f"Room {stay.booking.package}", 1, stay.nightly_price),
        )

    def _charge_meal(
        self,
        rng: Random,
        hotel: Hotel,
        stay: Stay,
        day: date,
        ready: datetime,
        kind: str,
        guests: int,
        price: int,
    ) -> None:
        """A bill from a restaurant or bar that the guest puts on their room."""
        outlet: Outlet = rng.choice([o for o in hotel.outlets if o.kind == kind])
        hours = (18.5, 22) if kind == "restaurant" else (20, 25)
        amount = Decimal(round(rng.gauss(price, price / 5) * guests * 20)) / 20
        # Till checks charged to a room are numbered from 5001, to keep them apart from the rest.
        prefix = f"{outlet.code}-{day:%Y%m%d}"
        self._checks[prefix] += 1
        check = f"{prefix}-{5000 + self._checks[prefix]}"
        when = max(moment(day, rng.uniform(*hours)), ready)
        self._add(
            when, Charged(stay, day, "FB", outlet.name, guests, max(amount, Decimal(4)), check)
        )


def number_rooms(hotel: Hotel) -> dict[str, dict[str, date]]:
    """Give every room a number, 30 to a floor, and mark it free from opening day."""
    rooms: dict[str, dict[str, date]] = {}
    count = 0
    for room_type, total in hotel.rooms.items():
        rooms[room_type] = {}
        for _ in range(total):
            rooms[room_type][str(100 * (1 + count // 30) + 1 + count % 30)] = settings.OPENING
            count += 1
    return rooms


def split[T](shares: dict[T, float]) -> tuple[list[T], list[float]]:
    return list(shares), list(shares.values())


def between(rng: Random, start: datetime, end: datetime) -> datetime:
    """A moment at least a few minutes after the start and before the end."""
    return start + (end - start) * rng.uniform(0.05, 0.98)
