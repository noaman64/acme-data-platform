"""The acme-ingest command."""

import argparse
import logging
from collections.abc import Sequence
from datetime import date

from acme_ingestion import jobs
from acme_ingestion.core.logs import set_up_logging
from acme_ingestion.core.raw_writer import manifest_key
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.windows import daily_windows, monthly_windows

log = logging.getLogger(__name__)


def extract(source: str, entity: str, start: date, end: date) -> None:
    """Collect data and save it to S3."""
    jobs.extract(source, entity, daily_windows(start, end))


def load(source: str, entity: str, start: date, end: date) -> None:
    """Copy collected data from S3 into the warehouse."""
    token = Settings().motherduck_token
    if token is None:
        raise ValueError("MOTHERDUCK_TOKEN is not set")
    manifests = [manifest_key(source, entity, window) for window in daily_windows(start, end)]
    jobs.load(manifests, token.get_secret_value())


def copy_pms(start: date, end: date) -> None:
    """Copy the front desk database's past, a month at a time, into S3 and the warehouse."""
    settings = Settings()
    if settings.motherduck_token is None or settings.pms_reader_password is None:
        raise ValueError("MOTHERDUCK_TOKEN and PMS_READER_PASSWORD must both be set")
    login = {
        "host": "127.0.0.1",
        "port": 5433,
        "dbname": "pms",
        "user": "pms_reader",
        "password": settings.pms_reader_password.get_secret_value(),
    }
    manifests = jobs.extract_pms(monthly_windows(start, end), login)
    token = settings.motherduck_token.get_secret_value()
    jobs.load(manifests, token)
    jobs.validate(manifests, token)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="acme-ingest")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, function in (("extract", extract), ("load", load)):
        command = commands.add_parser(name, help=function.__doc__)
        command.add_argument("--source", required=True)
        command.add_argument("--entity", required=True)
        command.add_argument("--start", required=True, type=date.fromisoformat)
        command.add_argument(
            "--end", required=True, type=date.fromisoformat, help="this day is not included"
        )
    copy = commands.add_parser("copy-pms", help=copy_pms.__doc__)
    copy.add_argument("--start", required=True, type=date.fromisoformat)
    copy.add_argument(
        "--end", required=True, type=date.fromisoformat, help="this day is not included"
    )
    options = parser.parse_args(arguments)
    if options.command != "copy-pms" and (options.source, options.entity) not in jobs.EXTRACTORS:
        known = ", ".join(f"{s} {e}" for s, e in jobs.EXTRACTORS)
        parser.error(f"unknown source and entity. Known: {known}")

    set_up_logging()
    try:
        if options.command == "copy-pms":
            copy_pms(options.start, options.end)
        else:
            run = extract if options.command == "extract" else load
            run(options.source, options.entity, options.start, options.end)
    except Exception:
        log.exception("%s failed", options.command)
        return 1
    return 0
