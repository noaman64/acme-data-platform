"""Runs the numbered SQL files that make what is inside Snowflake's raw database.

Each file runs once per environment, in order, and is written down in ops.migrations.
Snowflake can't undo a CREATE, so a file that fails half way keeps what it made so far. The
files use IF NOT EXISTS, so running them again carries on from there.

Run it with: make snowflake-migrate ENV=dev
"""

import argparse
import hashlib
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from acme_ingestion.loaders.snowflake_connection import Connection

log = logging.getLogger(__name__)

_FILE_NAME = re.compile(r"(\d{4})_[a-z0-9_]+\.sql")
_BUCKET_NAME = re.compile(r"[a-z0-9][a-z0-9.-]+")


@dataclass(frozen=True)
class Migration:
    name: str
    text: str

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()

    def commands(self, env: str, bucket: str) -> list[str]:
        """The commands in the file, with this environment's names filled in."""
        text = self.text.replace("__ENV__", env).replace("__LAKE_BUCKET__", bucket)
        code = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
        return [command.strip() for command in code.split(";") if command.strip()]


def read_migrations(folder: Path) -> list[Migration]:
    files = sorted(folder.glob("*.sql"))
    numbers = []
    for file in files:
        name = _FILE_NAME.fullmatch(file.name)
        if not name:
            raise ValueError(f"Not named like 0001_what_it_does.sql: {file.name}")
        numbers.append(name[1])
    if not files or len(set(numbers)) != len(numbers):
        raise ValueError(f"Expected files with different numbers in {folder}")
    return [Migration(file.name, file.read_text()) for file in files]


def migrate(
    connection: Connection, migrations: Sequence[Migration], env: str, bucket: str
) -> list[str]:
    """Run the migrations that this environment has not had yet. Returns their names."""
    if env not in ("dev", "uat", "prod"):
        raise ValueError(f"Not an environment: {env}")
    if not _BUCKET_NAME.fullmatch(bucket):
        raise ValueError(f"Not a bucket name: {bucket}")
    db = connection.cursor()
    record = f"raw_{env}.ops.migrations"
    db.execute(f"CREATE SCHEMA IF NOT EXISTS raw_{env}.ops")
    db.execute(
        f"""CREATE TABLE IF NOT EXISTS {record} (
            name VARCHAR NOT NULL,
            fingerprint VARCHAR NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL
        )"""
    )
    db.execute(f"SELECT name, fingerprint FROM {record}")
    applied: dict[str, str] = dict(db.fetchall())

    # Check everything before changing anything.
    known = {migration.name: migration.fingerprint for migration in migrations}
    for name, fingerprint in applied.items():
        if known.get(name) != fingerprint:
            raise ValueError(f"{name} was changed or removed after it ran. Add a new file instead.")

    waiting = [migration for migration in migrations if migration.name not in applied]
    for migration in waiting:
        for command in migration.commands(env, bucket):
            db.execute(command)
        db.execute(
            f"INSERT INTO {record} VALUES (%s, %s, current_timestamp)",
            [migration.name, migration.fingerprint],
        )
        log.info("migration applied: %s", migration.name)
    return [migration.name for migration in waiting]


def main() -> None:
    from acme_ingestion import jobs
    from acme_ingestion.core.logs import set_up_logging
    from acme_ingestion.core.settings import Settings
    from acme_ingestion.loaders.snowflake_connection import connect

    parser = argparse.ArgumentParser(description="Run Snowflake's SQL migrations.")
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    set_up_logging()
    settings = Settings()
    bucket = jobs.read_setting(settings, "lake_bucket")
    with connect(settings.acme_env) as connection:
        applied = migrate(connection, read_migrations(folder), settings.acme_env, bucket)
    log.info("%d migrations applied to %s", len(applied), settings.acme_env)


if __name__ == "__main__":
    main()
