"""Till files: one CSV per hotel per trading day, sent to the inbox/ folder in S3.

EPOS means electronic point of sale. A Lambda function checks each file as it arrives and
saves the good rows to raw/. Files can arrive days late, twice, or with changes. The hotel
and trading day come from inside the file, so a newer copy always replaces an older one.
"""

import csv
import io
import logging
import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from acme_ingestion.core.checking import CheckedRecords, TooManyRejectedError, check_records
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.windows import TillDay

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)

SOURCE = "epos"
ENTITY = "check_lines"
INBOX_KEY = re.compile(r"inbox/epos/([A-Z]{3})/[^/]+\.csv")
# More bad rows than this means something is wrong with the whole file.
MAX_REJECTED_SHARE = 0.10
MAX_BYTES = 20_000_000


class RejectedFileError(Exception):
    """The whole file is unusable. The sender has to fix it and send it again."""


class CheckLine(BaseModel):
    """What a row must look like. New columns are allowed, so they don't stop loading."""

    model_config = ConfigDict(extra="allow")

    outlet: str = Field(pattern=r"^[A-Z]{3}-[A-Z]\d+$")
    trading_day: date
    check_no: int = Field(gt=0)
    line_no: int = Field(gt=0)
    opened_at: datetime
    closed_at: datetime
    covers: int = Field(ge=0)
    item_code: str = Field(min_length=1)
    # Negative when an item is taken off the bill.
    quantity: int
    amount_pence: int
    payment: Literal["card", "cash", "room"]


def accept_file(s3: "S3Client", bucket: str, key: str, writer: RawWriter, run_id: str) -> Manifest:
    """Check one file and save its good rows. Safe to repeat."""
    found = INBOX_KEY.fullmatch(key)
    if not found:
        raise RejectedFileError("It must be a .csv file in a hotel's own folder")
    hotel = found[1]
    # Always the newest copy, even if this was started by an older one.
    answer = s3.get_object(Bucket=bucket, Key=key)
    if answer["ContentLength"] > MAX_BYTES:
        raise RejectedFileError("It is far bigger than a day's sales should be")
    rows = read_rows(answer["Body"].read())
    day = find_trading_day(rows)
    checked = check_records(rows, CheckLine)
    move_other_hotels(checked, hotel)

    window = TillDay(hotel, day)
    writer.write_rejected(SOURCE, ENTITY, window, run_id, checked.rejected)
    try:
        checked.require(MAX_REJECTED_SHARE)
    except TooManyRejectedError as error:
        raise RejectedFileError(str(error)) from error
    if new := rows[0].keys() - CheckLine.model_fields.keys() - {"item", "room_no", "loyalty_no"}:
        log.warning("new columns", extra={"key": key, "columns": sorted(new)})
    # Say which file each row came from, because raw/ has its own file names.
    records = [{**row, "_inbox_key": key} for row in checked.good]
    return writer.write(SOURCE, ENTITY, window, run_id, records)


def read_rows(body: bytes) -> list[dict[str, Any]]:
    """Every value stays as the text that was in the file."""
    try:
        reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as error:
        raise RejectedFileError(f"It can't be read as a CSV file: {error}") from error
    missing = {name for name, f in CheckLine.model_fields.items() if f.is_required()} - set(
        reader.fieldnames or []
    )
    if missing:
        raise RejectedFileError(f"These columns are missing: {', '.join(sorted(missing))}")
    if not rows:
        raise RejectedFileError("It has no rows")
    # Rows of the wrong length mean the file was cut off, or has commas in the wrong places.
    if any(None in row or None in row.values() for row in rows):
        raise RejectedFileError("Some rows have the wrong number of values")
    return rows


def find_trading_day(rows: list[dict[str, Any]]) -> date:
    days = {row["trading_day"] for row in rows}
    try:
        (day,) = days
        return date.fromisoformat(day)
    except ValueError as error:
        raise RejectedFileError("It must hold exactly one valid trading day") from error


def move_other_hotels(checked: CheckedRecords, hotel: str) -> None:
    """Reject rows from a hotel that doesn't own the folder."""
    good: list[Mapping[str, Any]] = []
    for row in checked.good:
        if row["outlet"].startswith(f"{hotel}-"):
            good.append(row)
        else:
            reasons = [f"outlet: does not belong to {hotel}"]
            checked.rejected.append({"record": row, "reasons": reasons})
    checked.good = good
