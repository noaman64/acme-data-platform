"""Sends till files to each environment's inbox in AWS, as the till company would."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

import boto3
import psycopg

from acme_simulator import settings
from acme_simulator.history import Systems
from acme_simulator.tills import LATE_BY, TillFile, Tills
from acme_simulator.world import moment

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)

REGION = "eu-west-2"
# After a restart, bills this old may still be needed for a file that is being sent late.
REMEMBER = LATE_BY + timedelta(days=3)


class Uploads:
    """Each environment that has been switched on remembers how far its files have been sent.

    The place is kept in the truth database, because none of the pretend systems should
    show it, and the AWS role can only add files, so it can't look at what is there.
    """

    def __init__(self, database: psycopg.Connection[Any]) -> None:
        self._database = database
        rows = database.execute(
            "SELECT writer, written_until FROM simulator.progress WHERE writer LIKE 'tills/%'"
        ).fetchall()
        self.places: dict[str, datetime] = {
            writer.removeprefix("tills/"): place for writer, place in rows
        }

    def oldest_day_needed(self) -> date:
        return (min(self.places.values()) - REMEMBER).date() if self.places else date.max

    def switch_on(self, env: str, start: datetime) -> None:
        """Start sending to an environment. Carries on if it was already on."""
        self.places.setdefault(env, start)

    def send(self, tills: Tills, until: datetime) -> int:
        """Send every file due before this time. Returns how many."""
        total = 0
        for env, place in self.places.items():
            files = list(tills.files(place, until))
            if files:
                upload(env, files)
                log.info("Sent %s till files to %s", len(files), env)
            self._save_place(env, until)
            total += len(files)
        return total

    def _save_place(self, env: str, until: datetime) -> None:
        # Saved after sending, so a sudden stop repeats files instead of missing them.
        self._database.execute(
            """INSERT INTO simulator.progress VALUES (%s, %s)
                ON CONFLICT (writer) DO UPDATE SET written_until = excluded.written_until""",
            [f"tills/{env}", until],
        )
        self.places[env] = until


def upload(env: str, files: list[TillFile]) -> None:
    # This login can only add files to this environment's till inbox.
    session = boto3.Session(profile_name=f"acme-{env}-tills", region_name=REGION)
    account = session.client("sts").get_caller_identity()["Account"]
    s3: S3Client = session.client("s3")
    bucket = f"acme-dp-{env}-lake-{account}-{REGION}"

    def put(file: TillFile) -> None:
        s3.put_object(Bucket=bucket, Key=f"inbox/epos/{file.hotel}/{file.name}", Body=file.body)

    with ThreadPoolExecutor(8) as pool:
        # Reading the results makes any error stop here.
        list(pool.map(put, files))


def send_past(env: str, database: psycopg.Connection[Any], until: datetime) -> int:
    """Switch an environment on by sending every file so far. Repeat it if it is cut off."""
    uploads = Uploads(database)
    uploads.switch_on(env, moment(settings.OPENING, 0))
    # Leave the other environments to the live simulator.
    uploads.places = {env: uploads.places[env]}
    systems = Systems(uploads.oldest_day_needed())
    for _ in systems.changes(until):
        pass
    return uploads.send(systems.tills, until)
