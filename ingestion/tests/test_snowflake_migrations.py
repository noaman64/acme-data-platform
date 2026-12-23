from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.loaders.snowflake_loader import SnowflakeLoader
from acme_ingestion.loaders.snowflake_migrations import Migration, migrate, read_migrations

from .conftest import BUCKET
from .fake_snowflake import FakeSnowflake

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

MIGRATIONS = read_migrations(Path(__file__).parents[2] / "warehouse/snowflake/migrations")
NAMES = [migration.name for migration in MIGRATIONS]


@pytest.fixture
def snowflake(s3: "S3Client") -> FakeSnowflake:
    return FakeSnowflake(s3, BUCKET, "raw_dev")


def test_each_migration_runs_once(snowflake: FakeSnowflake) -> None:
    assert migrate(snowflake, MIGRATIONS, "dev", BUCKET) == NAMES
    assert migrate(snowflake, MIGRATIONS, "dev", BUCKET) == []
    assert snowflake.rows("SELECT name FROM raw_dev.ops.migrations ORDER BY 1") == [
        (name,) for name in NAMES
    ]


def test_names_are_filled_in(snowflake: FakeSnowflake) -> None:
    migrate(snowflake, MIGRATIONS, "dev", BUCKET)
    everything = " ".join(snowflake.commands)
    assert "__" not in everything
    assert f"URL = 's3://{BUCKET}/raw/' STORAGE_INTEGRATION = s3_lake_dev" in everything


def test_only_new_migrations_run(snowflake: FakeSnowflake) -> None:
    migrate(snowflake, MIGRATIONS, "dev", BUCKET)
    new = Migration("0099_new.sql", "CREATE SCHEMA raw_dev.new;")
    assert migrate(snowflake, [*MIGRATIONS, new], "dev", BUCKET) == ["0099_new.sql"]


def test_a_failed_migration_can_be_run_again(snowflake: FakeSnowflake) -> None:
    snowflake.fail_on = "epos.check_lines"
    with pytest.raises(RuntimeError):
        migrate(snowflake, MIGRATIONS, "dev", BUCKET)
    snowflake.fail_on = None
    assert migrate(snowflake, MIGRATIONS, "dev", BUCKET) == NAMES[2:]


def test_changing_an_old_migration_is_refused(snowflake: FakeSnowflake) -> None:
    migrate(snowflake, MIGRATIONS, "dev", BUCKET)
    changed = Migration(NAMES[0], MIGRATIONS[0].text + "-- changed")
    with pytest.raises(ValueError, match="Add a new file"):
        migrate(snowflake, [changed, *MIGRATIONS[1:]], "dev", BUCKET)
    with pytest.raises(ValueError, match="Add a new file"):
        migrate(snowflake, MIGRATIONS[1:], "dev", BUCKET)


def test_raw_tables_match_what_the_loader_makes(snowflake: FakeSnowflake, s3: "S3Client") -> None:
    migrate(snowflake, MIGRATIONS, "dev", BUCKET)
    SnowflakeLoader(snowflake, "raw_dev", s3, BUCKET).ensure_raw_table("loader", "made")

    def columns(table: str) -> list[tuple[str, str]]:
        return [row[:2] for row in snowflake.rows(f"DESCRIBE raw_dev.{table}")]

    tables = snowflake.rows(
        """SELECT schema_name, table_name FROM duckdb_tables()
        WHERE database_name = 'raw_dev' AND schema_name NOT IN ('ops', 'loader')"""
    )
    assert len(tables) == 16
    for schema, table in tables:
        assert columns(f"{schema}.{table}") == columns("loader.made")


def test_run_records_match_the_other_loader(snowflake: FakeSnowflake, s3: "S3Client") -> None:
    migrate(snowflake, MIGRATIONS, "dev", BUCKET)
    snowflake.db.execute("ATTACH ':memory:' AS raw_duckdb")
    DuckDBLoader(snowflake.db, "raw_duckdb", s3, BUCKET)
    ours, theirs = (
        [row[:2] for row in snowflake.rows(f"DESCRIBE {database}.ops.ingestion_runs")]
        for database in ("raw_dev", "raw_duckdb")
    )
    assert ours == theirs


def test_bad_file_names_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="different numbers"):
        read_migrations(tmp_path)
    (tmp_path / "0001_one.sql").touch()
    (tmp_path / "0001_two.sql").touch()
    with pytest.raises(ValueError, match="different numbers"):
        read_migrations(tmp_path)
    (tmp_path / "three.sql").touch()
    with pytest.raises(ValueError, match="Not named like"):
        read_migrations(tmp_path)


@pytest.mark.parametrize(("env", "bucket"), [("test", BUCKET), ("dev", "x'; drop")])
def test_odd_names_are_refused(snowflake: FakeSnowflake, env: str, bucket: str) -> None:
    with pytest.raises(ValueError, match="Not a"):
        migrate(snowflake, MIGRATIONS, env, bucket)
