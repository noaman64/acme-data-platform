import csv
import io
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from acme_reference import load_reference
from acme_simulator import settings
from acme_simulator.changes import FinalRows
from acme_simulator.tills import LATE_BY, TillFile, Tills
from acme_simulator.world import World

from .conftest import TWO_HOTELS, UNTIL

START = datetime(2025, 1, 1, tzinfo=UTC)


def send(start: datetime, end: datetime, keep_from: date = settings.OPENING) -> list[TillFile]:
    tills = Tills(TWO_HOTELS, keep_from)
    for when, event in World(TWO_HOTELS).events(end):
        tills.note(when, event)
    return list(tills.files(start, end))


def rows(file: TillFile) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(file.body.decode())))


@pytest.fixture(scope="module")
def files(small_world: pytest.MonkeyPatch) -> list[TillFile]:
    return send(datetime(2024, 12, 23, tzinfo=UTC), UNTIL)


def test_room_bills_match_the_front_desk_to_the_penny(
    files: list[TillFile], final: FinalRows
) -> None:
    pence: defaultdict[str, int] = defaultdict(int)
    for file in files:
        if "resend" not in file.name:
            for row in rows(file):
                if row["payment"] == "room":
                    day = row["trading_day"].replace("-", "")
                    pence[f"{row['outlet']}-{day}-{row['check_no']}"] += int(row["amount_pence"])
    # The newest files, and any late ones, have not been sent yet.
    charged = {
        c["till_check_ref"]: c["amount"]
        for c in final.rows["pms", "folio_charges"].values()
        if c["till_check_ref"] and c["business_date"] < UNTIL.date() - timedelta(days=4)
    }
    assert charged
    assert all(Decimal(pence[ref]) / 100 == amount for ref, amount in charged.items())


def test_one_file_per_hotel_per_day(files: list[TillFile]) -> None:
    names = [file.name for file in files if "resend" not in file.name]
    assert len(names) == len(set(names))
    for file in files:
        found = {(row["outlet"][:3], row["trading_day"].replace("-", "")) for row in rows(file)}
        assert found == {tuple(file.name.removesuffix(".csv").split("_")[:2])}


def test_stopping_and_starting_sends_the_same_files(
    small_world: pytest.MonkeyPatch, files: list[TillFile]
) -> None:
    middle = UNTIL - timedelta(days=9, hours=7)
    # After a restart, only the last few days of bills are remembered.
    second = send(middle, UNTIL, keep_from=middle.date() - timedelta(days=5))
    assert second == [file for file in files if file.sent_at >= middle]


def test_late_and_repeated_files(small_world: pytest.MonkeyPatch) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "TILL_FILE_LATE", 1)
        patch.setattr(settings, "TILL_FILE_SENT_TWICE", 1)
        late = send(START, START + timedelta(days=5))
    day = date(2025, 1, 1)
    first, again = (f for f in late if f.name.startswith(f"YRK_{day:%Y%m%d}"))
    assert first.sent_at == datetime(2025, 1, 2, 4, tzinfo=UTC) + LATE_BY
    assert again.sent_at > first.sent_at
    assert again.body == first.body


def test_sales_after_midnight_belong_to_the_day_before(files: list[TillFile]) -> None:
    after_midnight = [r for f in files for r in rows(f) if r["opened_at"][:10] > r["trading_day"]]
    assert after_midnight
    assert all(row["opened_at"][11:13] in {"00", "01"} for row in after_midnight)


def test_every_real_hotel_has_a_till() -> None:
    assert all(hotel.outlets for hotel in load_reference().hotels)


def test_new_software_only_adds_tips_and_loses_some_covers(
    small_world: pytest.MonkeyPatch,
) -> None:
    end = START + timedelta(days=5)
    before = send(START, end)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "NEW_TILLS_FROM", date(2025, 1, 3))
        patch.setattr(settings, "LOSES_COVERS", 0.05)
        after = send(START, end)
    tips = lost = 0
    for old, new in zip(before, after, strict=True):
        if old.name[4:12] < "20250103":
            assert new == old
            continue
        for old_row, new_row in zip(rows(old), rows(new), strict=True):
            tips += int(new_row.pop("tip_pence"))
            if new_row["covers"] == "":
                lost += 1
                assert new_row["payment"] != "room"
                new_row["covers"] = old_row["covers"]
            assert new_row == old_row
    assert tips
    assert lost
