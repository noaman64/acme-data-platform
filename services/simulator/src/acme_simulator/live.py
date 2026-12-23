"""Carries on from the history in real time."""

import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Self

from boto3.exceptions import Boto3Error
from botocore.exceptions import BotoCoreError, ClientError

from acme_simulator.changes import TABLES, Change, save_change
from acme_simulator.history import Systems, connect
from acme_simulator.uploads import REMEMBER, Uploads

log = logging.getLogger(__name__)

# Save at most this much pretend time at once, so that stopping loses little work.
STEP = timedelta(hours=1)
PAUSE_SECONDS = 10
# How long to wait after failing to reach AWS.
TRY_AGAIN = timedelta(minutes=5)
# Docker checks that this file is recent, to see that the simulator is still working.
ALIVE = Path("/tmp/simulator-alive")


class Live:
    def __init__(self) -> None:
        self._connections = {database: connect(database) for database in TABLES}
        # Each database remembers its own place, because they are saved one after another.
        # If the simulator stops in between, only the ones that missed out are written.
        self._written_until = {database: self._read_place(database) for database in TABLES}
        self._uploads = Uploads(self._connections["truth"])
        self._next_upload = datetime.min.replace(tzinfo=UTC)
        self._systems = Systems(self._uploads.oldest_day_needed())
        # Work through the past again without saving it, to know what everyone was doing.
        self._now = min(self._written_until.values())
        for _ in self._systems.changes(self._now):
            pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        for connection in self._connections.values():
            connection.close()

    def _read_place(self, database: str) -> datetime:
        row: Any = (
            self._connections[database]
            .execute("SELECT written_until FROM simulator.progress WHERE writer = 'history'")
            .fetchone()
        )
        if row is None:
            raise ValueError(
                f"{database} has no history yet. Run make simulate-history first, "
                "or make simulate-companies if only the vendors database is empty"
            )
        place: datetime = row[0]
        return place

    def catch_up(self, until: datetime) -> int:
        """Write everything that has happened since last time. Returns how many changes."""
        total = 0
        while self._now < until:
            step = min(until, self._now + STEP)
            total += self._save(list(self._systems.changes(step)), step)
            self._now = step
        return total

    def send_till_files(self) -> None:
        """Send any files that are due. A problem with AWS must not stop the hotels."""
        if self._next_upload > datetime.now(UTC):
            return
        try:
            self._uploads.send(self._systems.tills, self._now)
        except (BotoCoreError, ClientError, Boto3Error) as error:
            log.warning("Could not send till files, will try again: %s", error)
            self._next_upload = datetime.now(UTC) + TRY_AGAIN
            return
        if self._uploads.places:
            self._systems.tills.forget_before((self._now - REMEMBER).date())

    def _save(self, changes: list[tuple[datetime, Change]], until: datetime) -> int:
        saved = 0
        for database, connection in self._connections.items():
            place = self._written_until[database]
            if until <= place:
                continue
            with connection.transaction(), connection.cursor() as cursor:
                for when, change in changes:
                    if change.database == database and when >= place:
                        save_change(cursor, when, change)
                        saved += 1
                cursor.execute(
                    "UPDATE simulator.progress SET written_until = %s WHERE writer = 'history'",
                    [until],
                )
            self._written_until[database] = until
        return saved


def run_live() -> None:
    log.info("Working through the past to find our place")
    with Live() as live:
        log.info("Ready")
        while True:
            if changes := live.catch_up(datetime.now(UTC)):
                log.info("Saved %s changes", changes)
            live.send_till_files()
            ALIVE.touch()
            time.sleep(PAUSE_SECONDS)
