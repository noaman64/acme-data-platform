"""The loyalty app, run by an outside company. Members type in their own details."""

from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from itertools import count
from random import Random
from typing import Any

from acme_simulator import settings
from acme_simulator.answers import Answers
from acme_simulator.changes import Change
from acme_simulator.people import Person, mistype, write_email, write_phone
from acme_simulator.world import AskedToBeDeleted, Charged, CheckedIn, CheckedOut, Event

TIERS = ((20_000, "gold"), (6_000, "silver"), (0, "bronze"))


class Loyalty:
    def __init__(self, answers: Answers) -> None:
        # Its own random numbers, so it never changes what the other systems record.
        self._rng = Random(f"{settings.SEED}/loyalty")
        self._answers = answers
        self._points_ids = count(1)
        self._earned: dict[str, int] = {}  # everyone who has joined, and their total so far
        self._balance: defaultdict[str, int] = defaultdict(int)
        self._entries: defaultdict[str, list[int]] = defaultdict(list)
        self._consent: dict[str, bool] = {}

    def write(self, when: datetime, event: Event) -> Iterator[Change]:
        match event:
            case CheckedIn(stay) if stay.booking.person.member_no:
                # Already known to the front desk by now, so this never adds a new person.
                person = stay.booking.person
                if person.member_no not in self._earned:
                    yield from self._join(when, person)
            case Charged(stay, _, "FB") if stay.booking.person.member_no in self._earned:
                yield from self._add_points(
                    stay.booking.person, int(event.amount * 5), "dining", event.till_check
                )
            case CheckedOut(stay) if stay.booking.person.member_no in self._earned:
                yield from self._leave_hotel(when, stay.booking.person, stay)
            case AskedToBeDeleted(person) if person.member_no in self._earned:
                yield from self._forget(person)
            case _:
                pass

    def _join(self, when: datetime, person: Person) -> Iterator[Change]:
        rng, member_no = self._rng, str(person.member_no)
        self._earned[member_no] = 0
        first, last = person.first_name, person.last_name
        style = rng.random()
        if style < 0.05:
            last = mistype(rng, last)
        name = f"{first[0]} {last}" if style > 0.92 else f"{first} {last}"
        self._consent[member_no] = rng.random() < 0.6
        born = date(1945, 1, 1) + timedelta(days=rng.randint(0, 21_500))
        values = {
            "member_no": member_no,
            # Some people use a different address for the app.
            "email": write_email(rng, rng.choice(person.emails))
            if rng.random() < 0.93
            else f"{last.lower().replace(chr(39), '')}{person.number}.app@example.org",
            "phone": write_phone(rng, person) if rng.random() < 0.7 else None,
            "full_name": name.lower() if rng.random() < 0.1 else name,
            "postcode": person.home.postcode if rng.random() < 0.85 else None,
            "date_of_birth": born if rng.random() < 0.8 else None,
            "tier": "bronze",
            "marketing_consent": self._consent[member_no],
            "consent_changed_at": when,
        }
        yield change("members", "insert", member_no, values)
        yield from self._answers.add(person, "loyalty", member_no)

    def _add_points(
        self, person: Person, points: int, reason: str, reference: str | None
    ) -> Iterator[Change]:
        member_no, points_id = str(person.member_no), next(self._points_ids)
        self._balance[member_no] += points
        self._entries[member_no].append(points_id)
        values = {
            "points_id": points_id,
            "member_no": member_no,
            "points": points,
            "reason": reason,
            "reference": reference,
        }
        yield change("points", "insert", points_id, values)

    def _leave_hotel(self, when: datetime, person: Person, stay: Any) -> Iterator[Change]:
        rng, member_no = self._rng, str(person.member_no)
        earned = int(stay.nightly_price * stay.booking.nights * 10)
        yield from self._add_points(person, earned, "stay", None)
        before = self._earned[member_no]
        self._earned[member_no] = before + earned
        if tier_for(before) != tier_for(before + earned):
            yield change("members", "update", member_no, {"tier": tier_for(before + earned)})
        if self._balance[member_no] > 5000 and rng.random() < 0.3:
            yield from self._add_points(person, -5000, "reward", None)
        if rng.random() < settings.CHANGES_CONSENT:
            self._consent[member_no] = not self._consent[member_no]
            consent = {
                "marketing_consent": self._consent[member_no],
                "consent_changed_at": when,
            }
            yield change("members", "update", member_no, consent)

    def _forget(self, person: Person) -> Iterator[Change]:
        """The app really deletes them, and everything about them."""
        member_no = str(person.member_no)
        for points_id in self._entries.pop(member_no, []):
            yield change("points", "delete", points_id, {})
        yield change("members", "delete", member_no, {})
        yield from self._answers.remove("loyalty", member_no)
        for known in (self._earned, self._balance, self._consent):
            known.pop(member_no, None)


def tier_for(earned: int) -> str:
    return next(name for least, name in TIERS if earned >= least)


def change(table: str, action: Any, key: str | int, values: dict[str, Any]) -> Change:
    return Change("vendors", f"loyalty.{table}", action, (key,), values)
