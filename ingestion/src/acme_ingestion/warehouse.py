"""Opens the warehouse named in ACME_WAREHOUSE: MotherDuck, or Snowflake during its trial.

The secret is MotherDuck's token, or the private key of Snowflake's user.
"""

from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from typing import TYPE_CHECKING, Any, Protocol

import duckdb

from acme_ingestion.core.settings import Settings
from acme_ingestion.loaders import Loader
from acme_ingestion.loaders import snowflake_connection as snowflake
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.loaders.snowflake_loader import SnowflakeLoader

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class Queries(Protocol):
    """Runs one command at a time, with ? for each value. DuckDB's connection already does."""

    def execute(self, command: str, values: Sequence[Any] = (), /) -> Any: ...


class SnowflakeQueries:
    def __init__(self, connection: snowflake.Connection) -> None:
        self._connection = connection

    def execute(self, command: str, values: Sequence[Any] = (), /) -> Any:
        cursor = self._connection.cursor()
        # Snowflake's Python package marks values with %s. None of our commands hold a real ?.
        cursor.execute(command.replace("?", "%s"), values)
        return cursor


@contextmanager
def open_loader(settings: Settings, s3: "S3Client", bucket: str, secret: str) -> Iterator[Loader]:
    """For loading raw data."""
    database = f"raw_{settings.acme_env}"
    if settings.acme_warehouse == "snowflake":
        with closing(snowflake.connect(settings.acme_env, secret)) as connection:
            yield SnowflakeLoader(connection, database, s3, bucket)
    else:
        with _open_motherduck(secret) as duck:
            yield DuckDBLoader(duck, database, s3, bucket)


@contextmanager
def open_queries(settings: Settings, secret: str, job: snowflake.Job) -> Iterator[Queries]:
    """For anything else. Snowflake gives each job its own role; MotherDuck has no roles."""
    if settings.acme_warehouse == "snowflake":
        with closing(snowflake.connect(settings.acme_env, secret, job)) as connection:
            yield SnowflakeQueries(connection)
    else:
        with _open_motherduck(secret) as duck:
            yield duck


def _open_motherduck(token: str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect("md:", config={"motherduck_token": token})
