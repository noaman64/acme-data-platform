from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from acme_simulator import settings
from acme_simulator.changes import Change, FinalRows
from acme_simulator.history import Systems
from acme_simulator.world import moment

UNTIL = datetime(2025, 3, 1, 12, tzinfo=UTC)


def test_carrying_on_gives_the_same_world(small_world: pytest.MonkeyPatch) -> None:
    """Stopping, starting and going in uneven steps must not change anything."""
    all_at_once = list(Systems().changes(UNTIL))
    systems = Systems()
    steps: list[tuple[datetime, Change]] = []
    now = UNTIL - timedelta(days=12, hours=5)
    while now < UNTIL:
        steps += systems.changes(now)
        now += timedelta(hours=7, minutes=13)
    steps += systems.changes(UNTIL)
    assert steps == all_at_once
    times = [when for when, _ in all_at_once]
    assert times == sorted(times)
    assert times[-1] < UNTIL


def test_no_room_is_given_to_two_guests(final: FinalRows) -> None:
    hotels = {row["stay_no"]: row["hotel_code"] for row in final.rows["pms", "stays"].values()}
    nights = Counter(
        (hotels[row["stay_no"]], row["room_no"], row["from_date"] + timedelta(days=night))
        for row in final.rows["pms", "room_assignments"].values()
        for night in range((row["to_date"] - row["from_date"]).days)
    )
    assert nights
    assert max(nights.values()) == 1


def test_bills_add_up(final: FinalRows) -> None:
    charged: defaultdict[int, Decimal] = defaultdict(Decimal)
    for charge in final.rows["pms", "folio_charges"].values():
        charged[charge["folio_no"]] += charge["amount"]
    for folio in final.rows["pms", "folios"].values():
        assert folio["total_amount"] == charged[folio["folio_no"]]


def test_front_desk_and_booking_platform_agree(final: FinalRows) -> None:
    bookings = {row["booking_ref"]: row for row in final.rows["booking", "bookings"].values()}
    stays = final.rows["pms", "stays"].values()
    booked = [stay for stay in stays if stay["booking_ref"]]
    assert {stay["booking_ref"] for stay in booked} == {
        reference for reference, row in bookings.items() if row["status"] != "pending"
    }
    for stay in booked:
        booking = bookings[stay["booking_ref"]]
        assert stay["departure_date"] == booking["departure_date"]
        assert (stay["status"] == "C") == (booking["status"] == "cancelled")
    assert any(stay["booking_ref"] is None for stay in stays)  # walk-ins


def test_every_guest_record_has_a_right_answer(final: FinalRows) -> None:
    answers = set(final.rows["truth", "person_records"])
    accounts = {("booking", str(key[0])) for key in final.rows["booking", "accounts"]}
    guests = {("pms", str(key[0])) for key in final.rows["pms", "guests"]}
    members = {("loyalty", key[0]) for key in final.rows["vendors", "loyalty.members"]}
    assert answers == accounts | guests | members


def test_some_people_have_several_records(final: FinalRows) -> None:
    owners = Counter(
        (row["person_id"], row["source_system"])
        for row in final.rows["truth", "person_records"].values()
    )
    assert max(owners.values()) > 1


def test_nobody_real_could_be_contacted(final: FinalRows) -> None:
    for (account,) in final.rows["booking", "accounts"]:
        row = final.rows["booking", "accounts"][account,]
        if row["email"]:
            assert row["email"].lower().split("@")[1] in {
                "example.com",
                "example.org",
                "example.net",
            }
        if row["phone"]:
            assert "7199" in row["phone"]


def test_mistakes_reach_the_front_desk(small_world: pytest.MonkeyPatch) -> None:
    with pytest.MonkeyPatch.context() as patch:
        for mistake in ("UNKNOWN_CODE", "NEGATIVE_QUANTITY", "BROKEN_EMAIL"):
            patch.setattr(settings, mistake, 1)
        changes = [change for _, change in Systems().changes(datetime(2024, 12, 27, tzinfo=UTC))]
    charges = [c.values for c in changes if (c.table, c.action) == ("folio_charges", "insert")]
    assert charges
    assert all(row["charge_code"] == "ZZ" and row["quantity"] < 0 for row in charges)
    emails = [c.values["email"] for c in changes if (c.table, c.action) == ("guests", "insert")]
    assert all(email is None or "@" not in email for email in emails)


@pytest.mark.parametrize(
    ("day", "hour", "expected"),
    [
        (date(2025, 1, 10), 15, datetime(2025, 1, 10, 15, tzinfo=UTC)),
        (date(2025, 7, 10), 15, datetime(2025, 7, 10, 14, tzinfo=UTC)),  # summer time
        (date(2025, 7, 10), 24.5, datetime(2025, 7, 10, 23, 30, tzinfo=UTC)),  # after midnight
        (date(2025, 3, 29), 26, datetime(2025, 3, 30, 1, tzinfo=UTC)),  # clocks go forward
    ],
)
def test_local_times_become_utc(day: date, hour: float, expected: datetime) -> None:
    assert moment(day, hour) == expected
