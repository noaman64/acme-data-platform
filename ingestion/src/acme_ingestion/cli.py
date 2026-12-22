"""The acme-ingest command."""

import argparse
import logging
import os
import subprocess
from collections.abc import Sequence
from datetime import UTC, date, datetime
from uuid import uuid4

import boto3

from acme_ingestion.core.logs import set_up_logging
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.web_client import WebClient
from acme_ingestion.core.windows import daily_windows
from acme_ingestion.sources import frankfurter

log = logging.getLogger(__name__)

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


def extract(source: str, entity: str, start: date, end: date) -> None:
    base_url, extractor = EXTRACTORS[source, entity]
    windows = list(daily_windows(start, end))
    settings = Settings()
    ssm = boto3.client("ssm", region_name=settings.aws_region)
    name = f"/acme-dp/{settings.acme_env}/config/lake_bucket"
    bucket = ssm.get_parameter(Name=name)["Parameter"]["Value"]
    s3 = boto3.client("s3", region_name=settings.aws_region)
    writer = RawWriter(s3, bucket, code_version=code_version())
    run_id = make_run_id()
    with WebClient(base_url, min_interval=0.2) as client:
        for window in windows:
            extractor(client, writer, window, run_id)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="acme-ingest")
    commands = parser.add_subparsers(dest="command", required=True)
    extract_command = commands.add_parser("extract", help="collect data and save it to S3")
    extract_command.add_argument("--source", required=True)
    extract_command.add_argument("--entity", required=True)
    extract_command.add_argument("--start", required=True, type=date.fromisoformat)
    extract_command.add_argument(
        "--end", required=True, type=date.fromisoformat, help="this day is not included"
    )
    options = parser.parse_args(arguments)
    if (options.source, options.entity) not in EXTRACTORS:
        known = ", ".join(f"{s} {e}" for s, e in EXTRACTORS)
        parser.error(f"unknown source and entity. Known: {known}")

    set_up_logging()
    try:
        extract(options.source, options.entity, options.start, options.end)
    except Exception:
        log.exception("extract failed")
        return 1
    return 0
