"""Writes what happens the way the front desk's system (the PMS) records it."""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import count
from random import Random
from typing import Any

from acme_simulator import settings
from acme_simulator.answers import Answers
from acme_simulator.changes import Change
from acme_simulator.people import Person, break_email, mistype, write_email, write_phone
from acme_simulator.world import (
    AskedToBeDeleted,
    Booked,
    Booking,
    BookingCancelled,
    BookingChanged,
    Charged,
    CheckedIn,
    CheckedOut,
    DayClosed,
    DidNotArrive,
    Event,
    MovedRoom,
    PaymentFailed,
    ProfilesMerged,
    Stay,
)


@dataclass(slots=True)
class Saved:
    stay_no: int
    guest_no: int
    assignment_no: int = 0
    folio_no: int = 0
    total: Decimal = Decimal(0)


class FrontDesk:
    def __init__(self, answers: Answers, references: dict[Booking, str]) -> None:
        self._rng = Random(f"{settings.SEED}/front desk")
        self._answers = answers
        self._references = references
        self._numbers = {
            name: count(start)
            for name, start in (
                ("guest", 10001),
                ("stay", 200001),
                ("assignment", 1),
                ("folio", 500001),
                ("charge", 1),
            )
        }
        self._guests: dict[int, list[int]] = {}  # each person's guest records
        self._guest_stays: defaultdict[int, list[int]] = defaultdict(list)
        self._saved: dict[Stay, Saved] = {}
        self._open_hotels: set[str] = set()

    def write(self, when: datetime, event: Event) -> Iterator[Change]:
        match event:
            case Booked(booking) if not booking.payment_fails:
                yield from self._reserve(booking)
            case BookingChanged(booking):
                for stay in booking.stays:
                    stay_no = self._saved[stay].stay_no
                    yield update("stays", stay_no, departure_date=booking.departure)
            case BookingCancelled(booking):
                yield from self._end_unused(when, booking, "C", "CX", "Late cancellation", None)
            case DidNotArrive(booking, day):
                yield from self._end_unused(when, booking, "N", "NS", "Did not arrive", day)
            case CheckedIn(stay, room_no, new_home):
                yield from self._check_in(when, stay, room_no)
                if new_home:
                    home = {
                        "address_line": new_home.address_line,
                        "town": new_home.town,
                        "region": new_home.region,
                        "postcode": new_home.postcode,
                    }
                    yield update("guests", self._saved[stay].guest_no, **home)
            case MovedRoom(stay, room_no, day):
                saved = self._saved[stay]
                yield update("room_assignments", saved.assignment_no, to_date=day)
                yield self._assign(saved, room_no, day, stay.booking.departure)
            case Charged():
                yield from self._charge(event)
            case CheckedOut(stay):
                saved = self._saved.pop(stay)
                yield update("stays", saved.stay_no, status="O", checked_out_at=when)
                yield update("folios", saved.folio_no, status="S", settled_at=when)
            case ProfilesMerged(person):
                yield from self._merge(person)
            case AskedToBeDeleted(person):
                # Only marked as deleted. If they come back, they get a new record.
                for guest_no in self._guests.pop(person.number, []):
                    yield update("guests", guest_no, is_deleted=True)
            case DayClosed(hotel, new_date):
                yield self._close_day(hotel, new_date)
            case PaymentFailed() | Booked():
                pass

    def _reserve(self, booking: Booking) -> Iterator[Change]:
        rng, person = self._rng, booking.person
        known = self._guests.setdefault(person.number, [])
        if not known or rng.random() < settings.SECOND_PROFILE:
            yield from self._add_guest(booking)
        guest_no = known[-1]
        reference = self._references.pop(booking, None)  # empty for walk-ins
        unknown_code = rng.random() < settings.UNKNOWN_CODE
        for stay in booking.stays:
            saved = Saved(next(self._numbers["stay"]), guest_no)
            self._saved[stay] = saved
            self._guest_stays[guest_no].append(saved.stay_no)
            yield insert(
                "stays",
                stay_no=saved.stay_no,
                guest_no=guest_no,
                hotel_code=booking.hotel,
                booking_ref=reference,
                group_code=booking.group,
                status="R",
                room_type=stay.room_type,
                package_code="??" if unknown_code else booking.package,
                nightly_rate=stay.nightly_price,
                arrival_date=booking.arrival,
                departure_date=booking.first_departure or booking.departure,
                adults=booking.adults,
                children=booking.children,
                checked_in_at=None,
                checked_out_at=None,
            )

    def _add_guest(self, booking: Booking) -> Iterator[Change]:
        """Staff type quickly, so details are missed, shortened or misspelled."""
        rng, person = self._rng, booking.person
        email: str | None = write_email(rng, booking.email)
        missing = 0.35 if booking.channel == "walk-in" else settings.MISSING_EMAIL
        if rng.random() < missing:
            email = None
        elif rng.random() < settings.BROKEN_EMAIL:
            email = break_email(rng, booking.email)
        first, last = person.first_name, person.last_name
        if rng.random() < 0.06:
            first = first[0]
        if rng.random() < settings.MISTYPED_NAME:
            last = mistype(rng, last)
        if rng.random() < 0.08:
            last = last.upper()
        postcode = person.home.postcode
        if rng.random() < 0.15:
            postcode = postcode.replace(" ", "").lower()
        guest_no = next(self._numbers["guest"])
        self._guests[person.number].append(guest_no)
        yield insert(
            "guests",
            guest_no=guest_no,
            title=rng.choice(("Mr", "Mrs", "Ms", "Dr", None, None)),
            first_name=first,
            last_name=last,
            email=email,
            phone=write_phone(rng, person) if rng.random() < 0.85 else None,
            address_line=person.home.address_line,
            town=person.home.town,
            region=person.home.region,
            postcode=postcode,
            loyalty_no=None,
            is_deleted=False,
        )
        yield from self._answers.add(person, "pms", guest_no)

    def _end_unused(
        self,
        when: datetime,
        booking: Booking,
        status: str,
        code: str,
        reason: str,
        day: date | None,
    ) -> Iterator[Change]:
        """A room that was booked but never used. There is a bill only if a fee is due."""
        for stay in booking.stays:
            saved = self._saved.pop(stay)
            yield update("stays", saved.stay_no, status=status)
            if booking.fee:
                yield self._open_folio(saved)
                fee = Charged(stay, day or when.date(), code, reason, 1, stay.nightly_price)
                yield from self._add_charge(saved, fee)
                yield update("folios", saved.folio_no, status="S", settled_at=when)

    def _check_in(self, when: datetime, stay: Stay, room_no: str) -> Iterator[Change]:
        saved, booking = self._saved[stay], stay.booking
        yield update("stays", saved.stay_no, status="I", checked_in_at=when)
        yield self._assign(saved, room_no, booking.arrival, booking.departure)
        yield self._open_folio(saved)
        if booking.person.member_no and self._rng.random() < 0.8:
            yield update("guests", saved.guest_no, loyalty_no=booking.person.member_no)

    def _assign(self, saved: Saved, room_no: str, start: date, end: date) -> Change:
        saved.assignment_no = next(self._numbers["assignment"])
        return insert(
            "room_assignments",
            assignment_no=saved.assignment_no,
            stay_no=saved.stay_no,
            room_no=room_no,
            from_date=start,
            to_date=end,
        )

    def _open_folio(self, saved: Saved) -> Change:
        saved.folio_no = next(self._numbers["folio"])
        return insert(
            "folios",
            folio_no=saved.folio_no,
            stay_no=saved.stay_no,
            status="O",
            total_amount=Decimal(0),
            settled_at=None,
        )

    def _charge(self, event: Charged) -> Iterator[Change]:
        yield from self._add_charge(self._saved[event.stay], event)

    def _add_charge(self, saved: Saved, event: Charged) -> Iterator[Change]:
        wrong_sign = self._rng.random() < settings.NEGATIVE_QUANTITY
        wrong_code = self._rng.random() < settings.UNKNOWN_CODE
        yield insert(
            "folio_charges",
            charge_no=next(self._numbers["charge"]),
            folio_no=saved.folio_no,
            business_date=event.business_date,
            charge_code="ZZ" if wrong_code else event.code,
            description=event.description,
            quantity=-event.quantity if wrong_sign else event.quantity,
            amount=event.amount,
            till_check_ref=event.till_check,
        )
        saved.total += event.amount
        yield update("folios", saved.folio_no, total_amount=saved.total)

    def _merge(self, person: Person) -> Iterator[Change]:
        """Keep the oldest guest record, and really delete the others."""
        kept, *others = self._guests.get(person.number) or [0]
        for guest_no in others:
            for stay_no in self._guest_stays.pop(guest_no, []):
                yield update("stays", stay_no, guest_no=kept)
                self._guest_stays[kept].append(stay_no)
            yield Change("pms", "guests", "delete", (guest_no,), {})
            yield from self._answers.remove("pms", guest_no)
        if others:
            self._guests[person.number] = [kept]
            for saved in self._saved.values():
                if saved.guest_no in others:
                    saved.guest_no = kept

    def _close_day(self, hotel: str, new_date: date) -> Change:
        if hotel in self._open_hotels:
            return update("business_dates", hotel, business_date=new_date)
        self._open_hotels.add(hotel)
        return insert("business_dates", hotel_code=hotel, business_date=new_date)


def insert(table: str, **values: Any) -> Change:
    return Change("pms", table, "insert", (next(iter(values.values())),), values)


def update(table: str, key: int | str, **values: Any) -> Change:
    return Change("pms", table, "update", (key,), values)
