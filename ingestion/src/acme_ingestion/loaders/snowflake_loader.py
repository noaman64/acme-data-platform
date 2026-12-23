"""Loads batches into Snowflake. Gives the same result as DuckDBLoader.

Snowflake reads the files from S3 itself, with COPY INTO. They go into a temporary table
first, and from there replace the earlier copy of the batch in one transaction.

COPY INTO can't go straight into the raw table, for two reasons. Snowflake remembers for 64
days which files a table has loaded and skips them, which would leave a reloaded batch empty.
And COPY INTO can't fill in our batch details beside the columns of a Parquet file.

The stage, the file formats and ops.ingestion_runs come from warehouse/snowflake/migrations.
"""

import hashlib
import io
import json
import logging
import re
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import batched
from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pyarrow.parquet as pq

from acme_ingestion.core.manifest import FileEntry, Manifest
from acme_ingestion.loaders.snowflake_connection import Connection, Cursor

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)

# Added to every raw row, to say where it came from.
_DETAILS = {
    "_batch_id": "VARCHAR",
    "_run_id": "VARCHAR",
    "_source_file": "VARCHAR",
    "_window_start": "TIMESTAMPTZ",
    "_window_end": "TIMESTAMPTZ",
    "_extracted_at": "TIMESTAMPTZ",
    "_loaded_at": "TIMESTAMPTZ",
}

# What ops.ingestion_runs holds, as in DuckDBLoader. The table comes from the migrations.
_RUNS = {
    "source": "VARCHAR",
    "entity": "VARCHAR",
    "batch_id": "VARCHAR",
    "run_id": "VARCHAR",
    "window_start": "TIMESTAMPTZ",
    "window_end": "TIMESTAMPTZ",
    "status": "VARCHAR",
    "rows_extracted": "BIGINT",
    "rows_loaded": "BIGINT",
    "bytes": "BIGINT",
    "code_version": "VARCHAR",
    "extracted_at": "TIMESTAMPTZ",
    "recorded_at": "TIMESTAMPTZ",
    "label": "VARCHAR",
    "rows_rejected": "BIGINT",
    "extract_seconds": "DOUBLE",
    "load_seconds": "DOUBLE",
    "columns": "ARRAY",
}

_SAFE_NAME = re.compile(r"[a-z][a-z0-9_]*")

# The folder that the stage points to. COPY INTO wants the rest of each file's name.
_STAGE_FOLDER = "raw/"
# The most files that one COPY INTO can name.
_MOST_FILES = 1000


class SnowflakeLoader:
    def __init__(
        self,
        connection: Connection,
        database: str,
        s3: "S3Client",
        bucket: str,
    ) -> None:
        self._db = connection
        self._database = _safe(database)
        self._ops = f"{self._database}.ops"
        self._runs = f"{self._ops}.ingestion_runs"
        self._s3 = s3
        self._bucket = bucket
        # Columns that a source has never sent before, by table. See _note_new_columns.
        self.new_columns: dict[str, list[str]] = {}

    def ensure_raw_table(self, source: str, entity: str) -> None:
        self._run(f"CREATE SCHEMA IF NOT EXISTS {self._database}.{_safe(source)}")
        # Each record is kept whole, as JSON. dbt splits it into columns later.
        details = ", ".join(f"{name} {kind} NOT NULL" for name, kind in _DETAILS.items())
        self._run(
            f"""CREATE TABLE IF NOT EXISTS {self._table(source, entity)}
                (record VARIANT NOT NULL, {details})"""
        )

    def load_batch(self, manifest: Manifest) -> int:
        self._load([manifest])
        log.info(
            "batch loaded",
            extra={
                "source": manifest.source,
                "entity": manifest.entity,
                "run_id": manifest.run_id,
                "window_start": manifest.window_start.isoformat(),
                "window_end": manifest.window_end.isoformat(),
                "rows": manifest.rows,
            },
        )
        return manifest.rows

    def load_batches(self, manifests: Sequence[Manifest]) -> int:
        """Load many small batches of one entity at once, all or nothing."""
        if not manifests:
            return 0
        # If the same batch is here twice, only the newest attempt counts.
        latest = {m.batch_id: m for m in sorted(manifests, key=lambda m: m.extracted_at)}
        batches = list(latest.values())
        self._load(batches)
        rows = sum(manifest.rows for manifest in batches)
        log.info(
            "batches loaded",
            extra={"source": batches[0].source, "batches": len(batches), "rows": rows},
        )
        return rows

    def newest_loaded(self, source: str, entity: str) -> datetime | None:
        """When the newest batch that has been loaded was collected."""
        found: tuple[datetime | None] = self._run(
            f"""SELECT max(extracted_at) FROM {self._runs}
                WHERE source = %s AND entity = %s AND status = 'loaded'""",
            [source, entity],
        ).fetchone()
        return found[0]

    def loaded_runs(self, source: str, entity: str) -> set[str]:
        found = self._run(
            f"""SELECT DISTINCT run_id FROM {self._runs}
                WHERE source = %s AND entity = %s AND status = 'loaded'""",
            [source, entity],
        ).fetchall()
        return {row[0] for row in found}

    def check_batch(self, manifest: Manifest) -> None:
        table = self._table(manifest.source, manifest.entity)
        (rows,) = self._run(
            f"SELECT count(*) FROM {table} WHERE _batch_id = %s AND _run_id = %s",
            [manifest.batch_id, manifest.run_id],
        ).fetchone()
        if rows != manifest.rows:
            raise ValueError(f"Expected {manifest.rows} rows in {table} but found {rows}")
        log.info("batch checked", extra={"run_id": manifest.run_id, "rows": rows})

    def keep_only(self, manifest: Manifest) -> None:
        """Remove older batches, for lists where only the newest one matters."""
        self._run(
            f"DELETE FROM {self._table(manifest.source, manifest.entity)} WHERE _window_end < %s",
            [manifest.window_end.isoformat()],
        )

    def count_missing(self, source: str, entity: str, keys: str, key: str) -> int:
        """How many IDs we hold that the source no longer lists.

        Rows that changed around the time of the list are left out, because the list
        could have been made just before they were saved.
        """
        (missing,) = self._run(
            f"""SELECT count(DISTINCT held.{_safe(key)}) FROM {self._table(source, entity)} AS held
                WHERE held.updated_at < (
                        SELECT max(_extracted_at) - INTERVAL '15 minutes'
                        FROM {self._table(source, keys)})
                    AND NOT EXISTS (
                        SELECT 1 FROM {self._table(source, keys)} AS listed
                        WHERE listed.{_safe(key)} = held.{_safe(key)})"""
        ).fetchone()
        return int(missing)

    def _record_runs(self, status: str, runs: list[tuple[Manifest, int]], seconds: float) -> None:
        now = datetime.now(UTC)
        self._insert_values(
            self._runs,
            _RUNS,
            [
                {
                    "source": manifest.source,
                    "entity": manifest.entity,
                    "batch_id": manifest.batch_id,
                    "run_id": manifest.run_id,
                    "window_start": manifest.window_start,
                    "window_end": manifest.window_end,
                    "status": status,
                    "rows_extracted": manifest.rows + manifest.rows_rejected,
                    "rows_loaded": rows,
                    "bytes": sum(file.bytes for file in manifest.files),
                    "code_version": manifest.code_version,
                    "extracted_at": manifest.extracted_at,
                    "recorded_at": now,
                    "label": manifest.label,
                    "rows_rejected": manifest.rows_rejected,
                    "extract_seconds": manifest.extract_seconds,
                    # Batches loaded together share the time equally, so adding them up is right.
                    "load_seconds": round(seconds / len(runs), 3),
                    "columns": manifest.columns,
                }
                for manifest, rows in runs
            ],
        )

    def _note_new_columns(self, batches: list[Manifest]) -> None:
        """Compare with every earlier batch. The first batch of a source is never news."""
        source, entity = batches[0].source, batches[0].entity
        found = self._run(
            f"""SELECT DISTINCT CAST(names.value AS VARCHAR)
                FROM {self._runs} AS runs, LATERAL FLATTEN(input => runs.columns) AS names
                WHERE runs.source = %s AND runs.entity = %s AND runs.status = 'loaded'""",
            [source, entity],
        ).fetchall()
        seen = {row[0] for row in found}
        sent = {name for manifest in batches for name in manifest.columns}
        if seen and (new := sorted(sent - seen)):
            log.warning("new columns", extra={"source": source, "entity": entity, "columns": new})
            self.new_columns.setdefault(f"{source}.{entity}", []).extend(new)

    def _load(self, batches: list[Manifest]) -> None:
        ((source, entity),) = {(m.source, m.entity) for m in batches}
        table = self._table(source, entity)
        files = [(manifest, entry) for manifest in batches for entry in manifest.files]
        is_parquet = any(entry.key.endswith(".parquet") for _, entry in files)
        # A Parquet file says what its columns are, so those tables are made from the file.
        if not is_parquet:
            self.ensure_raw_table(source, entity)
        started = time.monotonic()
        try:
            columns = self._check_files([entry for _, entry in files])
            if is_parquet:
                self._ensure_columns(source, table, columns)
            if files:
                self._copy(files, columns, is_parquet)
            self._replace(table, batches, columns, started, has_files=bool(files))
        except Exception:
            failed = [(manifest, 0) for manifest in batches]
            self._record_runs("failed", failed, time.monotonic() - started)
            raise

    def _check_files(self, entries: list[FileEntry]) -> dict[str, str]:
        """Check every file, and return the columns to load from them."""
        with ThreadPoolExecutor(8) as pool:
            found = list(pool.map(self._check_file, entries))
        columns = {name: kind for file in found for name, kind in file.items()}
        return columns or {"record": "VARIANT"}

    def _check_file(self, entry: FileEntry) -> dict[str, str]:
        """Snowflake reads the files itself, but can't check them against the manifest."""
        body = self._s3.get_object(Bucket=self._bucket, Key=entry.key)["Body"].read()
        if hashlib.sha256(body).hexdigest() != entry.sha256:
            raise ValueError(f"File does not match its manifest: {entry.key}")
        if not entry.key.endswith(".parquet"):
            return {}
        schema = pq.read_schema(io.BytesIO(body))
        return {_safe(field.name): _snowflake_type(field) for field in schema}

    def _ensure_columns(self, source: str, table: str, columns: dict[str, str]) -> None:
        """Make the table match its Parquet files. New columns are added, never removed."""
        wanted = columns | _DETAILS
        self._run(f"CREATE SCHEMA IF NOT EXISTS {self._database}.{_safe(source)}")
        listed = ", ".join(f"{name} {kind}" for name, kind in wanted.items())
        self._run(f"CREATE TABLE IF NOT EXISTS {table} ({listed})")
        # Snowflake stores names in capitals.
        found = self._run(f"DESCRIBE TABLE {table}").fetchall()
        existing = {row[0].lower() for row in found}
        for name in wanted.keys() - existing:
            log.warning("new column", extra={"table": table, "column": name})
            self._run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {wanted[name]}")

    def _copy(
        self, files: list[tuple[Manifest, FileEntry]], columns: dict[str, str], is_parquet: bool
    ) -> None:
        """Copy the files into a temporary table, which only this connection can see."""
        # Creating a table ends any transaction, so all of this happens before ours begins.
        listed = ", ".join(f"{name} {kind}" for name, kind in columns.items())
        self._run(
            f"""CREATE OR REPLACE TEMPORARY TABLE {self._ops}.arrived
                ({listed}, _source_file VARCHAR)"""
        )
        if is_parquet:
            source = f"@{self._ops}.lake"
            options = f"""FILE_FORMAT = (FORMAT_NAME = '{self._ops}.parquet_files')
                MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE
                INCLUDE_METADATA = (_source_file = METADATA$FILENAME)"""
        else:
            source = f"(SELECT $1, METADATA$FILENAME FROM @{self._ops}.lake)"
            options = f"FILE_FORMAT = (FORMAT_NAME = '{self._ops}.json_lines')"
        for some in batched(files, _MOST_FILES):
            names = [_name_in_stage(entry.key) for _, entry in some]
            # One bad row stops the load, because every row was checked when it was collected.
            # FORCE loads a file even if Snowflake thinks it has seen it before.
            self._run(
                f"""COPY INTO {self._ops}.arrived FROM {source}
                    FILES = ({_marks(names)})
                    {options}
                    ON_ERROR = ABORT_STATEMENT
                    FORCE = TRUE""",
                names,
            )

        # Says which batch each file belongs to.
        details = ", ".join(f"{name} {kind}" for name, kind in _DETAILS.items())
        self._run(f"CREATE OR REPLACE TEMPORARY TABLE {self._ops}.batch_files ({details})")
        now = datetime.now(UTC)
        self._insert_values(
            f"{self._ops}.batch_files",
            _DETAILS,
            [
                {
                    "_batch_id": m.batch_id,
                    "_run_id": m.run_id,
                    "_source_file": entry.key,
                    "_window_start": m.window_start,
                    "_window_end": m.window_end,
                    "_extracted_at": m.extracted_at,
                    "_loaded_at": now,
                }
                for m, entry in files
            ],
        )

    def _replace(
        self,
        table: str,
        batches: list[Manifest],
        columns: dict[str, str],
        started: float,
        *,
        has_files: bool,
    ) -> None:
        """All or nothing: if any step fails, the earlier copy is still there."""
        ids = [manifest.batch_id for manifest in batches]
        self._run("BEGIN TRANSACTION")
        try:
            self._run(f"DELETE FROM {table} WHERE _batch_id IN ({_marks(ids)})", ids)
            if has_files:
                self._run(
                    f"""INSERT INTO {table} ({", ".join([*columns, *_DETAILS])})
                        SELECT {", ".join(f"arrived.{name}" for name in columns)},
                            {", ".join(f"batch_files.{name}" for name in _DETAILS)}
                        FROM {self._ops}.arrived AS arrived
                        JOIN {self._ops}.batch_files AS batch_files
                            ON batch_files._source_file = arrived._source_file"""
                )
            found = self._run(
                f"""SELECT _batch_id, count(*) FROM {table}
                    WHERE _batch_id IN ({_marks(ids)}) GROUP BY _batch_id""",
                ids,
            ).fetchall()
            loaded = dict(found)
            for manifest in batches:
                rows = loaded.get(manifest.batch_id, 0)
                if rows != manifest.rows:
                    raise ValueError(
                        f"Loaded {rows} rows but expected {manifest.rows}: {manifest.batch_id}"
                    )
            self._note_new_columns(batches)
            done = [(manifest, manifest.rows) for manifest in batches]
            self._record_runs("loaded", done, time.monotonic() - started)
            self._run("COMMIT")
        except Exception:
            self._run("ROLLBACK")
            raise

    def _insert_values(self, table: str, kinds: dict[str, str], rows: list[dict[str, Any]]) -> None:
        """One command for them all, because each one is a trip to the warehouse and back.

        Every column is named, so that adding one later can't put values in the wrong place.
        """
        names = ", ".join(kinds)
        # Snowflake doesn't allow functions such as PARSE_JSON in VALUES, so they go outside it.
        converted = ", ".join(
            f"CAST({f'PARSE_JSON(given.{name})' if kind == 'ARRAY' else f'given.{name}'} AS {kind})"
            for name, kind in kinds.items()
        )
        marks = ", ".join([f"({_marks(list(kinds))})"] * len(rows))
        self._run(
            f"""INSERT INTO {table} ({names})
                SELECT {converted} FROM (VALUES {marks}) AS given ({names})""",
            [_as_text(row[name]) for row in rows for name in kinds],
        )

    def _run(self, command: str, values: Sequence[Any] | None = None) -> Cursor:
        cursor = self._db.cursor()
        cursor.execute(command, values)
        return cursor

    def _table(self, source: str, entity: str) -> str:
        return f"{self._database}.{_safe(source)}.{_safe(entity)}"


def _as_text(value: Any) -> Any:
    if isinstance(value, datetime):
        # Written out in full, so that the time zone is never left to guesswork.
        return value.isoformat()
    return json.dumps(value) if isinstance(value, list) else value


def _snowflake_type(field: pa.Field) -> str:
    kind = field.type
    if pa.types.is_decimal(kind):
        return f"DECIMAL({kind.precision}, {kind.scale})"
    for matches, name in (
        (pa.types.is_boolean, "BOOLEAN"),
        (pa.types.is_integer, "BIGINT"),
        (pa.types.is_string, "VARCHAR"),
        (pa.types.is_date, "DATE"),
    ):
        if matches(kind):
            return name
    if pa.types.is_timestamp(kind) and kind.tz:
        return "TIMESTAMPTZ"
    raise ValueError(f"Column {field.name} has a type we don't handle yet: {kind}")


def _name_in_stage(key: str) -> str:
    if not key.startswith(_STAGE_FOLDER):
        raise ValueError(f"Not in the folder that Snowflake can read: {key}")
    return key.removeprefix(_STAGE_FOLDER)


def _marks(values: Sequence[Any]) -> str:
    """A placeholder for each value, such as "%s, %s"."""
    return ", ".join(["%s"] * len(values))


def _safe(name: str) -> str:
    """Names can't be passed as values in SQL, so only allow simple ones."""
    if not _SAFE_NAME.fullmatch(name):
        raise ValueError(f"Not safe to use as a name in SQL: {name!r}")
    return name
