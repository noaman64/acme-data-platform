"""Writes what happens the way the online booking platform records it."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from random import Random
from typing import Any
from uuid import UUID

from acme_simulator import settings
from acme_simulator.answers import Answers
from acme_simulator.changes import Change
from acme_simulator.people import Person, make_id, write_email, write_phone
from acme_simulator.world import (
    AskedToBeDeleted,
    Booked,
    Booking,
    BookingCancelled,
    BookingChanged,
    CheckedIn,
    DidNotArrive,
    Event,
    PaymentFailed,
)

# No 0, O, 1 or I, which people mix up when reading a reference aloud.
REFERENCE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclass(slots=True)
class Saved:
    booking_id: UUID
    lines: list[UUID]
    payment_id: UUID
    paid: Decimal


class BookingPlatform:
    def __init__(self, answers: Answers, references: dict[Booking, str]) -> None:
        self._rng = Random(f"{settings.SEED}/booking platform")
        self._answers = answers
        # Shared with the front desk system, which stores each booking's reference.
        self._references = references
        self._used_references: set[str] = set()
        self._accounts: dict[str, UUID] = {}
        self._saved: dict[Booking, Saved] = {}

    def write(self, when: datetime, event: Event) -> Iterator[Change]:
        match event:
            case Booked(booking) if booking.channel != "walk-in":
                yield from self._book(booking)
            case BookingChanged(booking):
                yield from self._change(booking)
            case BookingCancelled(booking):
                yield from self._cancel(when, booking)
            case PaymentFailed(booking):
                yield from self._remove(booking)
            case CheckedIn(stay):
                self._saved.pop(stay.booking, None)  # nothing more changes here
            case DidNotArrive(booking):
                self._saved.pop(booking, None)
            case AskedToBeDeleted(person):
                yield from self._forget(person)
            case _:
                pass

    def _book(self, booking: Booking) -> Iterator[Change]:
        rng = self._rng
        if booking.email not in self._accounts:
            yield from self._open_account(booking.person, booking.email)
        booking_id, reference = make_id(rng), self._new_reference()
        self._references[booking] = reference
        departure = booking.first_departure or booking.departure
        total = total_price(booking, departure)
        yield insert(
            "bookings",
            booking_id=booking_id,
            booking_ref=reference,
            account_id=self._accounts[booking.email],
            hotel_code=booking.hotel,
            status="pending" if booking.payment_fails else "confirmed",
            channel=booking.channel,
            package_code=booking.package,
            group_ref=booking.group,
            arrival_date=booking.arrival,
            departure_date=departure,
            adults=booking.adults,
            children=booking.children,
            total_amount=total,
            currency="GBP",
            cancelled_at=None,
            cancellation_fee=None,
        )
        lines = []
        for stay in booking.stays:
            nights = (departure - booking.arrival).days
            lines.append(make_id(rng))
            yield insert(
                "booking_lines",
                booking_line_id=lines[-1],
                booking_id=booking_id,
                room_type=stay.room_type,
                quantity=1,
                nights=nights,
                nightly_price=stay.nightly_price,
                line_amount=stay.nightly_price * nights,
            )
        paid = total if booking.pays_in_full else round(total / 5, 2)
        saved = Saved(booking_id, lines, make_id(rng), paid)
        self._saved[booking] = saved
        status = "failed" if booking.payment_fails else "completed"
        yield self._payment(saved.payment_id, booking_id, "payment", status, paid)

    def _open_account(self, person: Person, email: str) -> Iterator[Change]:
        rng = self._rng
        account_id = self._accounts[email] = make_id(rng)
        yield insert(
            "accounts",
            account_id=account_id,
            email=write_email(rng, email),
            phone=write_phone(rng, person) if rng.random() < 0.9 else None,
            first_name=person.first_name,
            last_name=person.last_name,
            postcode=person.home.postcode,
        )
        yield from self._answers.add(person, "booking", account_id)

    def _change(self, booking: Booking) -> Iterator[Change]:
        saved = self._saved[booking]
        total = total_price(booking, booking.departure)
        yield update(
            "bookings", saved.booking_id, departure_date=booking.departure, total_amount=total
        )
        for line, stay in zip(saved.lines, booking.stays, strict=True):
            amount = stay.nightly_price * booking.nights
            yield update("booking_lines", line, nights=booking.nights, line_amount=amount)

    def _cancel(self, when: datetime, booking: Booking) -> Iterator[Change]:
        saved = self._saved.pop(booking)
        yield update(
            "bookings",
            saved.booking_id,
            status="cancelled",
            cancelled_at=when,
            cancellation_fee=booking.fee,
        )
        if saved.paid > booking.fee:
            refund = saved.paid - booking.fee
            yield self._payment(make_id(self._rng), saved.booking_id, "refund", "completed", refund)

    def _remove(self, booking: Booking) -> Iterator[Change]:
        """An unpaid booking is really deleted, not marked as deleted."""
        saved = self._saved.pop(booking)
        self._references.pop(booking, None)
        yield Change("booking", "payments", "delete", (saved.payment_id,), {})
        for line in saved.lines:
            yield Change("booking", "booking_lines", "delete", (line,), {})
        yield Change("booking", "bookings", "delete", (saved.booking_id,), {})

    def _forget(self, person: Person) -> Iterator[Change]:
        """Blank out their details. The bookings stay, because the accounts need them."""
        details = ("email", "phone", "first_name", "last_name", "postcode")
        for email in person.emails:
            if account_id := self._accounts.pop(email, None):
                yield update("accounts", account_id, **dict.fromkeys(details))

    def _payment(
        self, payment_id: UUID, booking_id: UUID, kind: str, status: str, amount: Decimal
    ) -> Change:
        return insert(
            "payments",
            payment_id=payment_id,
            booking_id=booking_id,
            kind=kind,
            method=self._rng.choices(("card", "paypal", "voucher"), (84, 13, 3))[0],
            status=status,
            amount=amount,
        )

    def _new_reference(self) -> str:
        while True:
            reference = "".join(self._rng.choices(REFERENCE_LETTERS, k=7))
            if reference not in self._used_references:
                self._used_references.add(reference)
                return reference


def total_price(booking: Booking, departure: date) -> Decimal:
    nightly = sum((stay.nightly_price for stay in booking.stays), Decimal(0))
    return nightly * (departure - booking.arrival).days


def insert(table: str, **values: Any) -> Change:
    return Change("booking", table, "insert", (next(iter(values.values())),), values)


def update(table: str, key: UUID, **values: Any) -> Change:
    return Change("booking", table, "update", (key,), values)
