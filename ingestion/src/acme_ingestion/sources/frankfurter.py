"""Daily exchange rates from Frankfurter, a free service that needs no key."""

import logging
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from acme_ingestion.core.checking import check_records
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import Window

log = logging.getLogger(__name__)

BASE_URL = "https://api.frankfurter.dev"
SOURCE = "frankfurter"
ENTITY = "rates"
BASE = "GBP"
QUOTES = ("EUR", "USD")
# Without this, the service mixes several banks and the numbers can change source.
PROVIDER = "ECB"


class Rate(BaseModel):
    """What a record must look like. New fields are allowed, so they don't stop loading."""

    model_config = ConfigDict(extra="allow")

    date: date
    base: str = Field(pattern=f"^{BASE}$")
    quote: str = Field(pattern=f"^({'|'.join(QUOTES)})$")
    rate: float = Field(gt=0, strict=True, allow_inf_nan=False)


def extract_rates(client: WebClient, writer: RawWriter, window: Window, run_id: str) -> Manifest:
    """Collect one day. No new rate at a weekend or on a holiday is normal."""
    day = window.start.date()
    params = {
        "base": BASE,
        "quotes": ",".join(QUOTES),
        "providers": PROVIDER,
        "date": day.isoformat(),
    }
    body = client.get("/v2/rates", params).json()
    if not isinstance(body, list):
        raise ValueError(f"Expected a list of rates, got {type(body).__name__}")

    checked = check_records(body, Rate)
    writer.write_rejected(SOURCE, ENTITY, window, run_id, checked.rejected)
    # Only two records arrive a day, so even one bad one means something is wrong.
    checked.require(max_rejected_share=0.0)

    # On days without a new rate, the service sends the last one it has.
    # That rate belongs to its own day, so it is not saved again under this one.
    dates = {date.fromisoformat(record["date"]) for record in checked.good}
    if any(found > day for found in dates):
        raise ValueError(f"Asked for {day} but got a later date")
    records = [r for r in checked.good if date.fromisoformat(r["date"]) == day]
    if not records:
        log.info("no new rate for this day", extra={"day": day, "latest": max(dates, default=None)})
    elif sorted(r["quote"] for r in records) != sorted(QUOTES):
        raise ValueError(f"Expected one rate each for {QUOTES} on {day}")

    return writer.write(SOURCE, ENTITY, window, run_id, records)
