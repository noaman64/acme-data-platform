"""Daily weather at each hotel, from Open-Meteo, which is free for non-commercial use.

Weather data by Open-Meteo.com, licensed under CC BY 4.0.

The newest days are estimates that get corrected over the next week or so. Each run reads the
last few days again, and dbt keeps the newest version of each day.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from acme_ingestion.core.checking import check_records
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.web_client import WebClient

log = logging.getLogger(__name__)

BASE_URL = "https://archive-api.open-meteo.com"
SOURCE = "open_meteo"
ENTITY = "daily_weather"
READ_AGAIN = timedelta(days=9)
VALUES = (
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "snowfall_sum",
    "sunshine_duration",
    "wind_speed_10m_max",
)


@dataclass(frozen=True)
class HotelDays:
    """The days to read for one hotel. The last day is included."""

    hotel: str
    first: date
    last: date

    @property
    def start(self) -> datetime:
        return datetime.combine(self.first, time(), tzinfo=UTC)

    @property
    def end(self) -> datetime:
        return datetime.combine(self.last + timedelta(days=1), time(), tzinfo=UTC)

    @property
    def label(self) -> str:
        return f"{self.hotel}_{self.first:%Y%m%d}_{self.last:%Y%m%d}"


class Weather(BaseModel):
    """Limits a little beyond the UK's records, to catch wrong units or places."""

    model_config = ConfigDict(extra="allow")

    hotel_code: str
    date: date
    weather_code: int = Field(ge=0, le=99)
    temperature_2m_max: float = Field(ge=-30, le=45)
    temperature_2m_min: float = Field(ge=-35, le=35)
    precipitation_sum: float = Field(ge=0, le=400)
    snowfall_sum: float = Field(ge=0, le=200)
    sunshine_duration: float = Field(ge=0, le=86_400)
    wind_speed_10m_max: float = Field(ge=0, le=300)


def recent_days(hotel: str, day: date) -> HotelDays:
    """This day and the ones before it that may have been corrected."""
    return HotelDays(hotel, day - READ_AGAIN, day)


def extract_weather(
    client: WebClient,
    writer: RawWriter,
    days: HotelDays,
    latitude: float,
    longitude: float,
    run_id: str,
) -> Manifest:
    body = client.get(
        "/v1/archive",
        {
            "latitude": str(latitude),
            "longitude": str(longitude),
            "start_date": days.first.isoformat(),
            "end_date": days.last.isoformat(),
            "daily": ",".join(VALUES),
            "timezone": "Europe/London",
        },
    ).json()
    checked = check_records(to_records(body, days), Weather)
    writer.write_rejected(SOURCE, ENTITY, days, run_id, checked.rejected)
    # A few days a year may really be odd, but a hotel's whole reply should never be.
    checked.require(max_rejected_share=0.2)
    return writer.write(SOURCE, ENTITY, days, run_id, checked.good)


def to_records(body: dict[str, Any], days: HotelDays) -> Iterator[dict[str, Any]]:
    """The service sends one list per value. Turn them into one record per day."""
    daily = body["daily"]
    expected = (days.last - days.first).days + 1
    if len(daily["time"]) != expected:
        raise ValueError(f"Asked for {expected} days but got {len(daily['time'])}")
    for row in zip(daily["time"], *(daily[name] for name in VALUES), strict=True):
        record = dict(zip(("date", *VALUES), row, strict=True))
        if any(record[name] is None for name in VALUES):
            # Normal for the newest day. A later run reads it again.
            log.info("not ready yet", extra={"hotel": days.hotel, "day": record["date"]})
            continue
        yield {"hotel_code": days.hotel, **record}
