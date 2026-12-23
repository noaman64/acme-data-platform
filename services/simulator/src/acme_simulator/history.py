"""Creates the past: everything that happened up to now, in one go."""

import heapq
import logging
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any

import psycopg
from acme_reference import load_reference
from psycopg import sql

from acme_simulator.answers import Answers
from acme_simulator.booking_platform import BookingPlatform
from acme_simulator.changes import TABLES, Change, FinalRows, save_history
from acme_simulator.companies import Companies
from acme_simulator.front_desk import FrontDesk
from acme_simulator.loyalty import Loyalty
from acme_simulator.tills import Tills
from acme_simulator.world import Booking, World

log = logging.getLogger(__name__)


class Systems:
    """The pretend world and every system that records it."""

    def __init__(self, tills_from: date = date.max) -> None:
        """The tills only remember bills from tills_from, which is normally never."""
        answers = Answers()
        references: dict[Booking, str] = {}
        reference = load_reference()
        self._world = World(reference)
        self._companies = Companies(reference)
        self.tills = Tills(reference, tills_from)
        # The booking platform goes first, because it makes the references.
        self._writers = (
            BookingPlatform(answers, references),
            FrontDesk(answers, references),
            Loyalty(answers),
        )

    def changes(self, until: datetime) -> Iterator[tuple[datetime, Change]]:
        """Every change since the last call, up to the given time, oldest first."""
        both = (self._world_changes(until), self._companies.changes(until))
        yield from heapq.merge(*both, key=lambda change: change[0])

    def _world_changes(self, until: datetime) -> Iterator[tuple[datetime, Change]]:
        for when, event in self._world.events(until):
            self.tills.note(when, event)
            for writer in self._writers:
                for change in writer.write(when, event):
                    yield when, change


def final_rows(until: datetime) -> FinalRows:
    final = FinalRows()
    for when, change in Systems().changes(until):
        final.apply(when, change)
    return final


def connect(database: str) -> "psycopg.Connection[tuple[object, ...]]":
    return psycopg.connect(
        host=os.environ.get("SOURCE_DBS_HOST", "127.0.0.1"),
        port=os.environ.get("SOURCE_DBS_PORT", "5433"),
        dbname=database,
        user="simulator",
        password=os.environ["SIMULATOR_PASSWORD"],
        autocommit=True,
    )


def create_history(until: datetime) -> None:
    final = final_rows(until)

    def save(database: str) -> dict[str, int]:
        with connect(database) as connection:
            return save_history(connection, database, final.rows, until)

    with ThreadPoolExecutor() as pool:
        for database, saved in zip(TABLES, pool.map(save, TABLES), strict=True):
            for table, rows in saved.items():
                log.info("%s.%s: %s rows", database, table, f"{rows:,}")


def add_companies() -> None:
    """Fill in the outside companies' past, beside hotels that already have a history.

    The simulator must be stopped. It stops at the same moment as the other databases, so
    the simulator carries on from there with all of them.
    """
    with connect("truth") as truth, connect("vendors") as vendors:
        found = truth.execute(
            "SELECT written_until FROM simulator.progress WHERE writer = 'history'"
        ).fetchone()
        if found is None:
            raise ValueError("There is no history yet. Run make simulate-history instead")
        until: Any = found[0]
        final = final_rows(until)
        members = [
            row
            for (system, _), row in final.rows["truth", "person_records"].items()
            if system == "loyalty"
        ]
        # Saved together: if the companies' data fails, the answers about members go too.
        with truth.transaction(), truth.cursor() as cursor:
            cursor.execute("DELETE FROM person_records WHERE source_system = 'loyalty'")
            columns = list(members[0])
            names = sql.SQL(", ").join(map(sql.Identifier, columns))
            command = sql.SQL("COPY person_records ({}) FROM STDIN").format(names)
            with cursor.copy(command) as copy:
                for row in members:
                    copy.write_row([row[column] for column in columns])
            for table, rows in save_history(vendors, "vendors", final.rows, until).items():
                log.info("%s: %s rows", table, f"{rows:,}")
