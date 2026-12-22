"""The acme-ingest command."""

import argparse
import logging
from collections.abc import Sequence
from datetime import date

from acme_ingestion import jobs
from acme_ingestion.core.logs import set_up_logging
from acme_ingestion.core.raw_writer import manifest_key
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.windows import daily_windows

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
    options = parser.parse_args(arguments)
    if (options.source, options.entity) not in jobs.EXTRACTORS:
        known = ", ".join(f"{s} {e}" for s, e in jobs.EXTRACTORS)
        parser.error(f"unknown source and entity. Known: {known}")

    set_up_logging()
    run = extract if options.command == "extract" else load
    try:
        run(options.source, options.entity, options.start, options.end)
    except Exception:
        log.exception("%s failed", options.command)
        return 1
    return 0
