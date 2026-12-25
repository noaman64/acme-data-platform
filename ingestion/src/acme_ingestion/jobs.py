"""The steps of a pipeline. The command line and Airflow both use these."""

import logging
import os
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import Any

import boto3
import duckdb
import psycopg
import pyarrow as pa
from acme_reference import load_reference

from acme_ingestion import alerts, exports
from acme_ingestion.core.manifest import Manifest, make_run_id
from acme_ingestion.core.raw_writer import RawWriter, manifest_key, read_manifest
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import UK, TillDay, Window
from acme_ingestion.loaders import Loader
from acme_ingestion.sources import booking_cdc, companies, epos, frankfurter, open_meteo, pms
from acme_ingestion.warehouse import open_loader, open_queries

log = logging.getLogger(__name__)

# Which code collects each web source and entity, and the address it calls.
EXTRACTORS = {
    (frankfurter.SOURCE, frankfurter.ENTITY): (frankfurter.BASE_URL, frankfurter.extract_rates),
}


def code_version() -> str:
    """The git commit this code came from, so any file can be traced back to it."""
    if version := os.environ.get("CODE_VERSION"):
        return version
    command = ["git", "describe", "--always", "--dirty"]
    try:
        return subprocess.run(command, capture_output=True, check=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def read_setting(settings: Settings, name: str) -> str:
    """A setting that Terraform saved in AWS, such as a bucket name."""
    ssm = boto3.client("ssm", region_name=settings.aws_region)
    path = f"/acme-dp/{settings.acme_env}/config/{name}"
    return ssm.get_parameter(Name=path)["Parameter"]["Value"]


def extract(source: str, entity: str, windows: Iterable[Window]) -> list[str]:
    """Collect data and save it to S3. Returns where each manifest is."""
    base_url, extractor = EXTRACTORS[source, entity]
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    writer = RawWriter(s3, read_setting(settings, "lake_bucket"), code_version=code_version())
    run_id = make_run_id()
    manifests = []
    with WebClient(base_url, min_interval=0.2) as client:
        for window in windows:
            extractor(client, writer, window, run_id)
            manifests.append(manifest_key(source, entity, window))
    return manifests


def extract_pms(windows: Iterable[Window], login: Mapping[str, Any]) -> list[str]:
    """Copy what changed at the front desk to S3. Returns where each manifest is."""
    return _read_pms(pms.extract_changes, windows, login)


def extract_pms_keys(window: Window, login: Mapping[str, Any]) -> list[str]:
    """Save a list of every ID that still exists at the front desk."""
    return _read_pms(pms.extract_keys, [window], login)


def _read_pms(
    read: Callable[..., list[Manifest]], windows: Iterable[Window], login: Mapping[str, Any]
) -> list[str]:
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    writer = RawWriter(s3, read_setting(settings, "lake_bucket"), code_version=code_version())
    run_id = make_run_id()
    with psycopg.connect(**login) as connection:
        return [
            manifest_key(pms.SOURCE, manifest.entity, window)
            for window in windows
            for manifest in read(connection, writer, window, run_id)
        ]


def extract_booking_changes() -> tuple[list[str], dict[str, int]]:
    """Copy new changes on the booking platform to S3.

    Returns where each manifest is, and the places to pass to save_booking_place.
    """
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    writer = RawWriter(s3, read_setting(settings, "lake_bucket"), code_version=code_version())
    consumer = booking_cdc.open_consumer(settings.kafka_servers, settings.acme_env)
    try:
        return booking_cdc.extract_changes(consumer, writer, make_run_id())
    finally:
        consumer.close()


def save_booking_place(places: Mapping[str, int]) -> None:
    """Don't read these changes again. Only call this once they are safely loaded."""
    settings = Settings()
    consumer = booking_cdc.open_consumer(settings.kafka_servers, settings.acme_env)
    try:
        booking_cdc.save_place(consumer, places)
    finally:
        consumer.close()


def extract_company(
    source: str, windows: Iterable[Window], address: str, login: str, secret: str
) -> list[str]:
    """Copy an outside company's records to S3. Returns where each manifest is."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    writer = RawWriter(s3, read_setting(settings, "lake_bucket"), code_version=code_version())
    run_id = make_run_id()
    sign_in = companies.COMPANIES[source].sign_in(login, secret)
    # They allow 100 requests in 10 seconds.
    with WebClient(address, min_interval=0.1, auth=sign_in) as client:
        return [
            manifest_key(source, manifest.entity, window)
            for window in windows
            for manifest in companies.extract(source, client, writer, window, run_id)
        ]


def extract_weather(hotel: str, day: date) -> str:
    """Collect one hotel's weather for a day and the days before it that may have changed."""
    return _read_weather([open_meteo.recent_days(hotel, day)])[0]


def extract_past_weather(windows: Iterable[Window]) -> list[str]:
    """Collect every hotel's weather for these windows."""
    hotels = [hotel.code for hotel in load_reference().hotels]
    return _read_weather(
        [
            open_meteo.HotelDays(hotel, w.start.date(), w.end.date() - timedelta(days=1))
            for w in windows
            for hotel in hotels
        ]
    )


def _read_weather(wanted: Iterable[open_meteo.HotelDays]) -> list[str]:
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    writer = RawWriter(s3, read_setting(settings, "lake_bucket"), code_version=code_version())
    run_id = make_run_id()
    places = {hotel.code: hotel for hotel in load_reference().hotels}
    manifests = []
    # Well inside their limit of 600 requests a minute.
    with WebClient(open_meteo.BASE_URL, min_interval=0.5) as client:
        for days in wanted:
            place = places[days.hotel]
            open_meteo.extract_weather(
                client, writer, days, place.latitude, place.longitude, run_id
            )
            manifests.append(manifest_key(open_meteo.SOURCE, open_meteo.ENTITY, days))
    return manifests


def keep_newest_copies(manifests: Iterable[str], secret: str) -> None:
    """For lists that are read whole each time, remove the older copies from the warehouse.

    They stay in S3. Someone who asked to be deleted then disappears from the raw tables too.
    """
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with open_loader(settings, s3, bucket, secret) as loader:
        for key in manifests:
            manifest = read_manifest(s3, bucket, key)
            if companies.COMPANIES[manifest.source].is_whole(manifest.entity):
                loader.keep_only(manifest)


def missing_till_files(now: datetime) -> list[str]:
    """Hotels whose file for the last finished trading day has not been accepted yet.

    Only asks S3, so waiting for files costs no warehouse time.
    """
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    # A trading day runs from 4am to 4am in the UK.
    day = (now.astimezone(UK) - timedelta(hours=4)).date() - timedelta(days=1)
    missing = []
    for hotel in load_reference().hotels:
        key = manifest_key(epos.SOURCE, epos.ENTITY, TillDay(hotel.code, day))
        if not s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1).get("Contents"):
            missing.append(hotel.code)
    if missing:
        log.warning("No till file for %s yet from: %s", day, ", ".join(missing))
    return missing


def find_new_till_files(secret: str) -> list[str]:
    """Where the manifest is for each till file accepted since the last load, oldest first.

    Goes by when a file was accepted, not its trading day, so late files are found too.
    """
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with open_loader(settings, s3, bucket, secret) as loader:
        newest = loader.newest_loaded(epos.SOURCE, epos.ENTITY)
        # Files accepted at nearly the same time can finish in any order, so look back a little.
        since = newest - timedelta(hours=1) if newest else None
        pages = s3.get_paginator("list_objects_v2").paginate(
            Bucket=bucket, Prefix=f"raw/{epos.SOURCE}/{epos.ENTITY}/"
        )
        found = sorted(
            (item["LastModified"], item["Key"])
            for page in pages
            for item in page.get("Contents", [])
            if item["Key"].endswith("/_manifest.json")
            and (since is None or item["LastModified"] >= since)
        )
        manifests = read_manifests(s3, bucket, [key for _, key in found])
        loaded = loader.loaded_runs(epos.SOURCE, epos.ENTITY)
    return [key for key, manifest in manifests.items() if manifest.run_id not in loaded]


def load_together(manifests: Sequence[str], secret: str) -> int:
    """Copy many small batches into the warehouse in a few large steps, and check them.

    Works through them in order, so a failure never leaves a gap that is skipped later.
    """
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    rows = 0
    with open_loader(settings, s3, bucket, secret) as loader:
        for keys in batched(manifests, 250):
            rows += loader.load_batches(list(read_manifests(s3, bucket, keys).values()))
    report_new_columns(loader)
    return rows


def report_new_columns(loader: Loader) -> None:
    for table, columns in loader.new_columns.items():
        alerts.new_columns(table, columns)


def copy_truth(login: Mapping[str, Any], motherduck_token: str) -> int:
    """Copy the simulator's true answers to dev, to mark the guest matching with.

    Not a real source: no real company has this, so it skips S3 and is replaced each time.
    It only goes to MotherDuck.
    """
    with psycopg.connect(**login) as source:
        rows = source.execute(
            "SELECT source_system, source_id, person_id::text FROM person_records"
        ).fetchall()
    systems, ids, people = zip(*rows, strict=True)
    answers = pa.table({"source_system": systems, "source_id": ids, "person_id": people})
    with duckdb.connect("md:", config={"motherduck_token": motherduck_token}) as connection:
        connection.register("answers", answers)
        connection.execute("CREATE SCHEMA IF NOT EXISTS raw_dev.truth")
        connection.execute(
            "CREATE OR REPLACE TABLE raw_dev.truth.person_records AS SELECT * FROM answers"
        )
    return len(rows)


def read_manifests(s3: Any, bucket: str, keys: Sequence[str]) -> dict[str, Manifest]:
    with ThreadPoolExecutor(8) as pool:
        return dict(zip(keys, pool.map(lambda k: read_manifest(s3, bucket, k), keys), strict=True))


def find_deleted_pms_rows(manifests: Iterable[str], secret: str) -> dict[str, int]:
    """Count the rows we hold that were deleted at the front desk, using the newest lists."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with open_loader(settings, s3, bucket, secret) as loader:
        for key in manifests:
            loader.keep_only(read_manifest(s3, bucket, key))
        missing = {
            table: loader.count_missing(pms.SOURCE, table, pms.key_list(table), pms.TABLES[table])
            for table in pms.KEY_TABLES
        }
    log.info("deleted rows found: %s", missing)
    return missing


def load(manifests: Iterable[str], secret: str) -> int:
    """Copy collected data from S3 into the warehouse. Returns the number of rows."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with open_loader(settings, s3, bucket, secret) as loader:
        rows = sum(loader.load_batch(read_manifest(s3, bucket, key)) for key in manifests)
    report_new_columns(loader)
    return rows


def validate(manifests: Iterable[str], secret: str) -> None:
    """Check the warehouse holds exactly the rows that were collected."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with open_loader(settings, s3, bucket, secret) as loader:
        for key in manifests:
            loader.check_batch(read_manifest(s3, bucket, key))


def export(name: str, day: date, secret: str) -> int:
    """Save a list from the warehouse as a file in S3. Returns the number of rows."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "artifacts_bucket")
    with open_queries(settings, secret, "transformer") as queries:
        rows = exports.export(queries, f"analytics_{settings.acme_env}", s3, bucket, name, day)
    log.info("exported %s", name, extra={"rows": rows})
    return rows


def save_dbt_results(folder: Path, name: str) -> list[str]:
    """Copy dbt's record of a run to the artifacts bucket. Returns the files saved."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "artifacts_bucket")
    saved = []
    for file in ("manifest.json", "run_results.json", "sources.json"):
        if (folder / file).exists():
            key = f"dbt/{name}/{file}"
            s3.put_object(Bucket=bucket, Key=key, Body=(folder / file).read_bytes())
            saved.append(key)
    return saved


def reload_from_s3(source: str, entity: str, secret: str) -> int:
    """Load everything S3 still holds for one raw table, without asking the source again.

    Safe to repeat, because each batch replaces its earlier copy. Returns the number of rows.
    """
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=f"raw/{source}/{entity}/"
    )
    found = [item["Key"] for page in pages for item in page.get("Contents", [])]
    keys = [key for key in found if key.endswith("/_manifest.json")]
    if not keys:
        raise ValueError(f"S3 holds nothing for {source} {entity}")
    manifests = read_manifests(s3, bucket, keys)
    if _is_whole_list(source, entity):
        # Older copies may hold people who have since asked to be deleted.
        keys = [max(keys, key=lambda key: manifests[key].window_end)]
    if any(file.key.endswith(".parquet") for key in keys for file in manifests[key].files):
        return load(keys, secret)
    return load_together(keys, secret)


def _is_whole_list(source: str, entity: str) -> bool:
    """Whether each batch is a complete copy, so that only the newest one counts."""
    if source == pms.SOURCE:
        return entity in {pms.key_list(table) for table in pms.KEY_TABLES}
    return source in companies.COMPANIES and companies.COMPANIES[source].is_whole(entity)
