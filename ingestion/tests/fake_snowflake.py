"""A pretend Snowflake: a DuckDB database in memory that understands the commands we send.

It copies the behaviour that could catch us out: COPY INTO skips files that a table has
already loaded, and creating a table ends the transaction. It can't show that Snowflake
itself accepts our commands. Only a real account can.
"""

import gzip
import io
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import duckdb
import pyarrow.parquet as pq

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

# How DuckDB writes what Snowflake calls something else.
TRANSLATIONS = [
    (r"\bTEMPORARY TABLE\b", "TABLE"),
    (r"\bVARIANT\b", "JSON"),
    (r"\bARRAY\b", "VARCHAR[]"),
    (r"\bPARSE_JSON\(", "json("),
    (r"\bLATERAL FLATTEN\(input => (\S+)\) AS (\w+)", r"unnest(\1) AS \2 (value)"),
    (r"\bDESCRIBE TABLE\b", "DESCRIBE"),
    (r"(CREATE TABLE IF NOT EXISTS \S+) LIKE (\S+)", r"\1 AS FROM \2 LIMIT 0"),
    (r"%s", "?"),
]


class FakeSnowflake:
    def __init__(self, s3: "S3Client", bucket: str, database: str = "raw_test") -> None:
        self.db = duckdb.connect(":memory:")
        self.db.execute(f"ATTACH ':memory:' AS {database}")
        self.db.execute(f"CREATE SCHEMA {database}.ops")
        self.commands: list[str] = []
        self.fail_on: str | None = None
        self._s3 = s3
        self._bucket = bucket
        self._in_transaction = False
        self._loaded: set[tuple[str, str]] = set()

    def cursor(self) -> "FakeSnowflake":
        return self

    def execute(self, command: str, params: Sequence[Any] | None = None, /) -> None:
        command = " ".join(command.split())
        self.commands.append(command)
        if self.fail_on and re.search(self.fail_on, command):
            raise RuntimeError("pretend failure")
        kind = command.split()[0]
        if kind in ("CREATE", "ALTER", "DROP") and self._in_transaction:
            raise AssertionError(f"This would end the transaction early: {command}")
        if kind in ("BEGIN", "COMMIT", "ROLLBACK"):
            self._in_transaction = kind == "BEGIN"
        if kind == "COPY":
            self._copy(command, list(params or []))
        elif re.match(r"CREATE (STAGE|FILE FORMAT) ", command):
            return
        else:
            for theirs, ours in TRANSLATIONS:
                command = re.sub(theirs, ours, command)
            if match := re.match(r"CREATE OR REPLACE TABLE (\S+)", command):
                self._loaded = {(t, file) for t, file in self._loaded if t != match[1]}
            self.db.execute(command, list(params) if params is not None else None)

    def fetchone(self) -> Any:
        return self.db.fetchone()

    def fetchall(self) -> Any:
        return self.db.fetchall()

    def rows(self, query: str) -> list[Any]:
        return self.db.execute(query).fetchall()

    def _copy(self, command: str, names: list[str]) -> None:
        match = re.match(r"COPY INTO (\S+) ", command)
        assert match and "ON_ERROR = ABORT_STATEMENT" in command
        assert len(names) <= 1000, "Snowflake allows 1000 files at most"
        table = match[1]
        for name in names:
            if (table, name) in self._loaded and "FORCE = TRUE" not in command:
                continue
            self._loaded.add((table, name))
            # The stage points to raw/, but the file's full name is what comes back.
            key = f"raw/{name}"
            body = self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read()
            if "parquet_files" in command:
                self.db.register("file", pq.read_table(io.BytesIO(body)))
                self.db.execute(
                    f"INSERT INTO {table} BY NAME SELECT *, ? AS _source_file FROM file", [key]
                )
                self.db.unregister("file")
            else:
                for line in gzip.decompress(body).splitlines():
                    self.db.execute(f"INSERT INTO {table} VALUES (?, ?)", [line.decode(), key])
