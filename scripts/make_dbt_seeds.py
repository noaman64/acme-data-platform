"""Writes the dbt seeds that come from the shared hotel list and bank holidays.

Run it after changing either file: uv run python scripts/make_dbt_seeds.py
A test fails if the seeds no longer match.
"""

import csv
import io
from pathlib import Path

from acme_reference import load_bank_holidays, load_reference

SEEDS = Path(__file__).resolve().parents[1] / "transform" / "seeds"
NATIONS = {"scotland": "Scotland", "england_and_wales": "Wales"}


def make_seeds() -> dict[str, str]:
    hotels = load_reference().hotels
    return {
        "hotels.csv": write(
            ("hotel_code", "hotel_name", "region", "latitude", "longitude", "bank_holidays"),
            [
                (
                    hotel.code,
                    hotel.name,
                    hotel.region,
                    hotel.latitude,
                    hotel.longitude,
                    "scotland" if hotel.region == "Scotland" else "england_and_wales",
                )
                for hotel in hotels
            ],
        ),
        "hotel_rooms.csv": write(
            ("hotel_code", "room_type", "rooms"),
            [(h.code, room_type, rooms) for h in hotels for room_type, rooms in h.rooms.items()],
        ),
        "outlets.csv": write(
            ("outlet_code", "hotel_code", "outlet_name", "outlet_kind", "has_outdoor_seating"),
            [
                (o.code, hotel.code, o.name, o.kind, str(o.outdoor_seating).lower())
                for hotel in hotels
                for o in hotel.outlets
            ],
        ),
        "bank_holidays.csv": write(
            ("nation", "holiday_date"),
            [
                (nation, day)
                for nation, region in NATIONS.items()
                for day in sorted(load_bank_holidays(region))
            ],
        ),
    }


def write(columns: tuple[str, ...], rows: list[tuple[object, ...]]) -> str:
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return text.getvalue()


if __name__ == "__main__":
    for name, body in make_seeds().items():
        (SEEDS / name).write_text(body, encoding="utf-8")
        print(f"Wrote {name}")
