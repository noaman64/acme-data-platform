"""The acme-simulate command."""

import argparse
import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from acme_simulator.history import create_history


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
    options = parser.parse_args(arguments)
    if options.until.tzinfo is None:
        parser.error("--until needs a time zone, such as +00:00")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    create_history(options.until)
    return 0
