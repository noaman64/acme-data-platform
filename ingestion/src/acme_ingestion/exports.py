"""Saves a warehouse table as a file that another system can pick up.

The other system reads the file whenever it likes, so neither waits for the other.
"""

import csv
import hashlib
import io
import json
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

    from acme_ingestion.warehouse import Queries

# Each export's table and columns. The other system relies on these names and their order, so
# add new ones at the end and agree any other change with whoever uses the file.
LAPSED_GUESTS = "lapsed_guests"
EXPORTS = {
    LAPSED_GUESTS: (
        "marts.mart_lapsed_guests",
        [
            "guest_id",
            "email",
            "first_name",
            "home_region",
            "loyalty_tier",
            "favourite_hotel",
            "stays",
            "last_stayed_on",
        ],
    ),
}


def export(
    queries: "Queries",
    database: str,
    s3: "S3Client",
    bucket: str,
    name: str,
    day: date,
) -> int:
    """Save one export for one day, replacing any earlier try. Returns the number of rows."""
    table, columns = EXPORTS[name]
    rows = queries.execute(
        f"SELECT {', '.join(columns)} FROM {database}.{table} ORDER BY {columns[0]}"
    ).fetchall()
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    body = text.getvalue().encode()

    folder = f"exports/{name}/date={day.isoformat()}"
    s3.put_object(Bucket=bucket, Key=f"{folder}/{name}.csv", Body=body, ContentType="text/csv")
    # Written last. If it is there, the file beside it is complete.
    summary = {
        "file": f"{name}.csv",
        "columns": columns,
        "rows": len(rows),
        "sha256": hashlib.sha256(body).hexdigest(),
        "made_at": datetime.now(UTC).isoformat(),
    }
    s3.put_object(
        Bucket=bucket,
        Key=f"{folder}/_manifest.json",
        Body=json.dumps(summary, indent=2).encode(),
        ContentType="application/json",
    )
    return len(rows)
