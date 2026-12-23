"""The same jobs must work whichever warehouse is chosen."""

from datetime import date
from typing import TYPE_CHECKING, Any

import duckdb
import pytest
from acme_ingestion import cli, exports, jobs, warehouse
from acme_ingestion.core.raw_writer import RawWriter, manifest_key
from acme_ingestion.core.settings import Settings
from acme_ingestion.core.windows import daily_windows
from acme_ingestion.freshness import write_results
from acme_ingestion.loaders import snowflake_connection
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.loaders.snowflake_loader import SnowflakeLoader

from .conftest import BUCKET
from .fake_snowflake import FakeSnowflake
from .test_snowflake_migrations import MIGRATIONS

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

(DAY,) = daily_windows(date(2026, 10, 1), date(2026, 10, 2))


class Recorder:
    """Stands in for a Snowflake connection, and remembers the commands."""

    def __init__(self) -> None:
        self.commands: list[tuple[str, Any]] = []
        self.closed = False

    def cursor(self) -> "Recorder":
        return self

    def execute(self, command: str, params: Any = None, /) -> "Recorder":
        self.commands.append((command, params))
        return self

    def fetchone(self) -> Any: ...

    def fetchall(self) -> Any:
        return [("1", "a@example.com")]

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def snowflake(monkeypatch: pytest.MonkeyPatch) -> tuple[Recorder, list[tuple[Any, ...]]]:
    recorder, sign_ins = Recorder(), []

    def connect(*options: Any) -> Recorder:
        sign_ins.append(options)
        return recorder

    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setenv("ACME_WAREHOUSE", "snowflake")
    monkeypatch.setattr(snowflake_connection, "connect", connect)
    return recorder, sign_ins


def test_motherduck_is_used_unless_told_otherwise(
    s3: "S3Client", monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.delenv("ACME_WAREHOUSE", raising=False)
    real_connect = duckdb.connect
    monkeypatch.setattr(duckdb, "connect", lambda *_, **__: real_connect())
    monkeypatch.setattr(DuckDBLoader, "__init__", lambda *_: None)
    with warehouse.open_loader(Settings(), s3, BUCKET, "token") as loader:
        assert isinstance(loader, DuckDBLoader)


def test_an_unknown_warehouse_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setenv("ACME_WAREHOUSE", "bigquery")
    with pytest.raises(ValueError, match="acme_warehouse"):
        Settings()


def test_loading_goes_to_snowflake(
    s3: "S3Client", monkeypatch: pytest.MonkeyPatch, snowflake: tuple[Any, list[tuple[Any, ...]]]
) -> None:
    fake = FakeSnowflake(s3, BUCKET, database="raw_dev")
    for command in MIGRATIONS[1].commands("dev", BUCKET):
        fake.execute(command)
    monkeypatch.setattr(fake, "close", lambda: None, raising=False)
    monkeypatch.setattr(snowflake_connection, "connect", lambda *_: fake)
    monkeypatch.setattr(jobs, "read_setting", lambda settings, name: BUCKET)
    writer = RawWriter(s3, BUCKET, code_version="test")
    writer.write("frankfurter", "rates", DAY, "run1", [{"quote": "EUR", "rate": 1.17}])
    keys = [manifest_key("frankfurter", "rates", DAY)]
    assert jobs.load(keys, "key") == 1
    jobs.validate(keys, "key")


def test_each_job_signs_in_as_itself(
    s3: "S3Client", snowflake: tuple[Recorder, list[tuple[Any, ...]]]
) -> None:
    recorder, sign_ins = snowflake
    with warehouse.open_loader(Settings(), s3, BUCKET, "key") as loader:
        assert isinstance(loader, SnowflakeLoader)
    assert recorder.closed
    with warehouse.open_queries(Settings(), "key", "transformer") as queries:
        exports.EXPORTS["test"] = ("marts.guests", ["guest_id", "email"])
        rows = exports.export(queries, "analytics_dev", s3, BUCKET, "test", date(2026, 12, 23))
    del exports.EXPORTS["test"]
    assert rows == 1
    assert sign_ins == [("dev", "key"), ("dev", "key", "transformer")]


def test_values_are_marked_the_way_snowflake_wants(
    snowflake: tuple[Recorder, list[tuple[Any, ...]]],
) -> None:
    recorder, _ = snowflake
    with warehouse.open_queries(Settings(), "key", "loader") as queries:
        write_results(queries, "raw_dev", [{"day": "2026-12-23", "table_name": "dim_date"}])
    command, values = next(c for c in recorder.commands if c[0].startswith("INSERT"))
    assert command.endswith("(day, table_name) VALUES (%s, %s)")
    assert values == ["2026-12-23", "dim_date"]


def test_the_command_line_finds_the_right_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setenv("SNOWFLAKE_ACCOUNT", "a")
    monkeypatch.setenv("SNOWFLAKE_USER", "u")
    monkeypatch.setenv("SNOWFLAKE_PRIVATE_KEY", "the key")
    monkeypatch.setenv("MOTHERDUCK_TOKEN", "the token")
    assert cli.warehouse_secret(Settings()) == "the token"
    monkeypatch.setenv("ACME_WAREHOUSE", "snowflake")
    assert cli.warehouse_secret(Settings()) == "the key"
