"""The steps of a pipeline. The command line and Airflow both use these."""

import os
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import boto3
import duckdb

from acme_ingestion.core.raw_writer import RawWriter, manifest_key, read_manifest
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import Window
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources import frankfurter

# Which code collects each source and entity, and the address it calls.
EXTRACTORS = {
    (frankfurter.SOURCE, frankfurter.ENTITY): (frankfurter.BASE_URL, frankfurter.extract_rates),
}


def make_run_id() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"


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


def load(manifests: Iterable[str], motherduck_token: str) -> int:
    """Copy collected data from S3 into the warehouse. Returns the number of rows."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with duckdb.connect("md:", config={"motherduck_token": motherduck_token}) as connection:
        loader = DuckDBLoader(connection, f"raw_{settings.acme_env}", s3, bucket)
        return sum(loader.load_batch(read_manifest(s3, bucket, key)) for key in manifests)


def validate(manifests: Iterable[str], motherduck_token: str) -> None:
    """Check the warehouse holds exactly the rows that were collected."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = read_setting(settings, "lake_bucket")
    with duckdb.connect("md:", config={"motherduck_token": motherduck_token}) as connection:
        loader = DuckDBLoader(connection, f"raw_{settings.acme_env}", s3, bucket)
        for key in manifests:
            loader.check_batch(read_manifest(s3, bucket, key))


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
