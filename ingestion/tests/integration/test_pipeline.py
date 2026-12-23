"""The whole pipeline: collect, load, then build with dbt. Nothing real is reached."""

import os
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import httpx
import pyarrow as pa
from acme_ingestion.core.raw_writer import RawWriter, manifest_key, read_manifest
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import Window, daily_windows
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources.frankfurter import BASE_URL, extract_rates

from ..conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

GUEST_TEXT = (
    "title first_name last_name email phone address_line town region postcode loyalty_no"
).split()
DAY = timedelta(days=1)
MONDAY = datetime(2026, 10, 5, tzinfo=UTC)
TRANSFORM = Path(__file__).parents[3] / "transform"
RATES = {
    "2026-10-01": {"EUR": 1.1713, "USD": 1.3234},
    "2026-10-02": {"EUR": 1.176, "USD": 1.3201},
}


def pretend_service(request: httpx.Request) -> httpx.Response:
    """Like the real one, sends the last rate it has when there is no new one."""
    day = max(d for d in RATES if d <= request.url.params["date"])
    records = [
        {"date": day, "base": "GBP", "quote": quote, "rate": rate}
        for quote, rate in RATES[day].items()
    ]
    return httpx.Response(200, json=records)


def dbt(folder: Path, *command: str) -> None:
    environment = {**os.environ, "DBT_LOCAL_FOLDER": str(folder), "DBT_TARGET_PATH": str(folder)}
    environment.pop("VIRTUAL_ENV", None)
    result = subprocess.run(
        ["uv", "run", "dbt", *command, "--target", "local"],
        cwd=TRANSFORM,
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def load_guests(
    s3: "S3Client", folder: Path, window: Window, guests: list[dict[str, Any]], listed: list[int]
) -> None:
    """Load guests as the hourly copy does, and the weekly list of who exists."""
    writer = RawWriter(s3, BUCKET, code_version="test")
    details = [(name, pa.string()) for name in GUEST_TEXT]
    times = [(name, pa.timestamp("us", tz="UTC")) for name in ("created_at", "updated_at")]
    columns = pa.schema([("guest_no", pa.int32()), *details, ("is_deleted", pa.bool_()), *times])
    tables = {
        "guests": pa.Table.from_pylist(guests, schema=columns),
        "guests_keys": pa.table({"guest_no": pa.array(listed, pa.int32())}),
    }
    with duckdb.connect(str(folder / "raw_local.duckdb")) as db:
        loader = DuckDBLoader(db, "raw_local", s3, BUCKET)
        for entity, table in tables.items():
            manifest = writer.write_table("pms", entity, window, "run", table)
            loader.load_batch(manifest)
        loader.keep_only(manifest)


def guest(number: int, town: str, updated_at: datetime) -> dict[str, Any]:
    details = {"last_name": "Smith", "email": "A.Smith@example.com", "town": town, "region": town}
    times = {"created_at": MONDAY, "updated_at": updated_at}
    return {"guest_no": number, "is_deleted": False, **details, **times}


def run_pipeline(s3: "S3Client", folder: Path, run_id: str) -> tuple[list[Any], list[Any]]:
    """Runs Thursday to Saturday. Returns the raw records and the final table."""
    writer = RawWriter(s3, BUCKET, code_version="test")
    windows = list(daily_windows(date(2026, 10, 1), date(2026, 10, 4)))
    with WebClient(BASE_URL, transport=httpx.MockTransport(pretend_service)) as client:
        for window in windows:
            extract_rates(client, writer, window, run_id)
    with duckdb.connect(str(folder / "raw_local.duckdb")) as db:
        loader = DuckDBLoader(db, "raw_local", s3, BUCKET)
        for window in windows:
            loader.load_batch(
                read_manifest(s3, BUCKET, manifest_key("frankfurter", "rates", window))
            )
        raw = db.execute("SELECT record::VARCHAR FROM frankfurter.rates ORDER BY 1").fetchall()
    dbt(folder, "build", "--select", "+fct_exchange_rates")
    with duckdb.connect(str(folder / "analytics_local.duckdb"), read_only=True) as db:
        final = db.execute("SELECT * FROM marts.fct_exchange_rates ORDER BY ALL").fetchall()
    return raw, final


def test_running_three_times_gives_the_same_result(s3: "S3Client", tmp_path: Path) -> None:
    dbt(tmp_path, "deps")
    load_guests(s3, tmp_path, Window(MONDAY, MONDAY + DAY), [guest(1, "Leeds", MONDAY)], [1])
    first, second, third = (run_pipeline(s3, tmp_path, f"run{n}") for n in (1, 2, 3))
    raw, final = first
    assert (len(raw), len(final)) == (4, 4)  # two days, two currencies, nothing for Saturday
    assert first == second == third


def test_guest_history_is_kept(s3: "S3Client", tmp_path: Path) -> None:
    """The front desk forgets old addresses and deleted guests. The snapshot must not."""

    def history() -> list[Any]:
        dbt(tmp_path, "build", "--select", "+snp_pms__guests")
        with duckdb.connect(str(tmp_path / "analytics_local.duckdb"), read_only=True) as db:
            return db.execute(
                "SELECT guest_no, region, dbt_valid_from::TIMESTAMPTZ, dbt_valid_to IS NULL"
                " FROM snapshots.snp_pms__guests ORDER BY guest_no, dbt_valid_from"
            ).fetchall()

    dbt(tmp_path, "deps")
    tuesday = MONDAY + DAY
    first = Window(MONDAY, tuesday)
    load_guests(s3, tmp_path, first, [guest(1, "Leeds", MONDAY), guest(2, "Bath", MONDAY)], [1, 2])
    original = [(1, "Leeds", MONDAY, True), (2, "Bath", MONDAY, True)]
    assert history() == original
    assert history() == original  # running again adds nothing

    # Guest 1 moves, and guest 2 is no longer on the list.
    second = Window(tuesday, tuesday + DAY)
    load_guests(s3, tmp_path, second, [guest(1, "Cardiff", tuesday)], [1])
    assert history() == [
        (1, "Leeds", MONDAY, False),
        (1, "Cardiff", tuesday, True),
        (2, "Bath", MONDAY, False),
    ]
