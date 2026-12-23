"""The acme-simulate command."""

import argparse
import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from acme_simulator.history import add_companies, connect, create_history
from acme_simulator.live import run_live
from acme_simulator.uploads import send_past


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="acme-simulate")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("history", help="fill the empty source databases with the past")
    command.add_argument(
        "--until",
        type=datetime.fromisoformat,
        default=datetime.now(UTC).replace(microsecond=0),
        help="stop at this time, such as 2025-02-01T00:00+00:00. Normally now",
    )
    commands.add_parser("live", help="carry on from the history in real time, until stopped")
    commands.add_parser("companies", help="add the outside companies to an existing history")
    command = commands.add_parser(
        "till-files", help="send an environment every till file so far, and switch it on"
    )
    command.add_argument("--env", required=True, choices=("dev", "uat", "prod"))
    options = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if options.command == "live":
        run_live()
        return 0
    if options.command == "companies":
        add_companies()
        return 0
    if options.command == "till-files":
        with connect("truth") as database:
            sent = send_past(options.env, database, datetime.now(UTC))
        logging.info("Sent %s till files to %s", sent, options.env)
        return 0
    if options.until.tzinfo is None:
        parser.error("--until needs a time zone, such as +00:00")
    create_history(options.until)
    return 0
