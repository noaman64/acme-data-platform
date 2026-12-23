"""The acme-ingest command."""

import argparse
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, time

from acme_ingestion import jobs
from acme_ingestion.core.logs import set_up_logging
from acme_ingestion.core.raw_writer import manifest_key
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.windows import Window, daily_windows, monthly_windows
from acme_ingestion.loaders.snowflake_connection import SnowflakeSettings
from acme_ingestion.sources import companies

log = logging.getLogger(__name__)


def warehouse_secret(settings: Settings) -> str:
    """What the warehouse in use asks for: see warehouse.py."""
    if settings.acme_warehouse == "snowflake":
        return SnowflakeSettings().private_key.get_secret_value()
    if settings.motherduck_token is None:
        raise ValueError("MOTHERDUCK_TOKEN is not set")
    return settings.motherduck_token.get_secret_value()


def extract(source: str, entity: str, start: date, end: date) -> None:
    """Collect data and save it to S3."""
    jobs.extract(source, entity, daily_windows(start, end))


def load(source: str, entity: str, start: date, end: date) -> None:
    """Copy collected data from S3 into the warehouse."""
    secret = warehouse_secret(Settings())
    manifests = [manifest_key(source, entity, window) for window in daily_windows(start, end)]
    jobs.load(manifests, secret)


def reload(source: str, entity: str) -> None:
    """Load everything S3 still holds for one raw table, without asking the source again."""
    secret = warehouse_secret(Settings())
    rows = jobs.reload_from_s3(source, entity, secret)
    log.info("reloaded", extra={"source": source, "entity": entity, "rows": rows})


def copy_pms(start: date, end: date) -> None:
    """Copy the front desk database's past, a month at a time, into S3 and the warehouse."""
    settings = Settings()
    token = warehouse_secret(settings)
    if settings.pms_reader_password is None:
        raise ValueError("PMS_READER_PASSWORD is not set")
    login = {
        "host": "127.0.0.1",
        "port": 5433,
        "dbname": "pms",
        "user": "pms_reader",
        "password": settings.pms_reader_password.get_secret_value(),
    }
    manifests = jobs.extract_pms(monthly_windows(start, end), login)
    jobs.load(manifests, token)
    jobs.validate(manifests, token)


def copy_truth() -> None:
    """Copy the simulator's true answers to dev, to mark the guest matching with."""
    settings = Settings()
    if settings.motherduck_token is None or settings.truth_reader_password is None:
        raise ValueError("MOTHERDUCK_TOKEN and TRUTH_READER_PASSWORD must both be set")
    if settings.acme_env != "dev":
        raise ValueError("The answers only belong in dev")
    login = {
        "host": "127.0.0.1",
        "port": 5433,
        "dbname": "truth",
        "user": "truth_reader",
        "password": settings.truth_reader_password.get_secret_value(),
    }
    rows = jobs.copy_truth(login, settings.motherduck_token.get_secret_value())
    log.info("answers copied", extra={"rows": rows})


def copy_weather(start: date, end: date) -> None:
    """Collect every hotel's past weather, a month at a time, into S3 and the warehouse."""
    secret = warehouse_secret(Settings())
    manifests = jobs.extract_past_weather(monthly_windows(start, end))
    jobs.load_together(manifests, secret)


def copy_company(source: str, start: date, end: date) -> None:
    """Copy an outside company's past, a month at a time, into S3 and the warehouse."""
    settings = Settings()
    login, secret = {
        "procurement": ("", settings.procurement_api_key),
        "workforce": ("acme-hotels", settings.workforce_client_secret),
        "loyalty": ("", settings.loyalty_api_key),
    }[source]
    token = warehouse_secret(settings)
    if secret is None:
        raise ValueError(f"The login for {source} is not set")
    # Lists without filters are read whole each time, so one window is enough.
    filtered = companies.COMPANIES[source].changed is not None
    whole = Window(*(datetime.combine(day, time(), tzinfo=UTC) for day in (start, end)))
    windows = monthly_windows(start, end) if filtered else [whole]
    address = "http://127.0.0.1:8090"
    manifests = jobs.extract_company(source, windows, address, login, secret.get_secret_value())
    jobs.load(manifests, token)
    jobs.validate(manifests, token)
    jobs.keep_newest_copies(manifests, token)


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
    again = commands.add_parser("reload", help=reload.__doc__)
    again.add_argument("--source", required=True)
    again.add_argument("--entity", required=True)
    copy = commands.add_parser("copy-pms", help=copy_pms.__doc__)
    commands.add_parser("copy-truth", help=copy_truth.__doc__)
    weather = commands.add_parser("copy-weather", help=copy_weather.__doc__)
    company = commands.add_parser("copy-company", help=copy_company.__doc__)
    company.add_argument("--source", required=True, choices=list(companies.COMPANIES))
    for command in (copy, weather, company):
        command.add_argument("--start", required=True, type=date.fromisoformat)
        command.add_argument(
            "--end", required=True, type=date.fromisoformat, help="this day is not included"
        )
    options = parser.parse_args(arguments)
    if (
        options.command in ("extract", "load")
        and (options.source, options.entity) not in jobs.EXTRACTORS
    ):
        known = ", ".join(f"{s} {e}" for s, e in jobs.EXTRACTORS)
        parser.error(f"unknown source and entity. Known: {known}")

    set_up_logging()
    try:
        if options.command == "copy-pms":
            copy_pms(options.start, options.end)
        elif options.command == "copy-truth":
            copy_truth()
        elif options.command == "copy-weather":
            copy_weather(options.start, options.end)
        elif options.command == "copy-company":
            copy_company(options.source, options.start, options.end)
        elif options.command == "reload":
            reload(options.source, options.entity)
        else:
            run = extract if options.command == "extract" else load
            run(options.source, options.entity, options.start, options.end)
    except Exception:
        log.exception("%s failed", options.command)
        return 1
    return 0
