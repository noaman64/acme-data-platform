"""Loads batches into DuckDB, either on this computer or hosted by MotherDuck."""

import hashlib
import logging
import re
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb

from acme_ingestion.core.manifest import FileEntry, Manifest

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

# One row for each time a batch was loaded, or failed to load. It answers "what loaded
# yesterday, how many rows, and how long did it take?" Rows from before a column was added
# have nothing in it.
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
    "columns": "VARCHAR[]",
}

_SAFE_NAME = re.compile(r"[a-z][a-z0-9_]*")


class DuckDBLoader:
    def __init__(
        self,
        connection: duckdb.DuckDBPyConnection,
        database: str,
        s3: "S3Client",
        bucket: str,
    ) -> None:
        self._db = connection
        self._database = _safe(database)
        self._s3 = s3
        self._bucket = bucket
        # Columns that a source has never sent before, by table. See _note_new_columns.
        self.new_columns: dict[str, list[str]] = {}
        self._db.execute(f"CREATE SCHEMA IF NOT EXISTS {self._database}.ops")
        self._runs = f"{self._database}.ops.ingestion_runs"
        columns = ", ".join(f"{name} {kind}" for name, kind in _RUNS.items())
        self._db.execute(f"CREATE TABLE IF NOT EXISTS {self._runs} ({columns})")
        existing = {row[0] for row in self._db.execute(f"DESCRIBE {self._runs}").fetchall()}
        for name in [name for name in _RUNS if name not in existing]:
            self._db.execute(
                f"ALTER TABLE {self._runs} ADD COLUMN IF NOT EXISTS {name} {_RUNS[name]}"
            )

    def ensure_raw_table(self, source: str, entity: str) -> None:
        self._db.execute(f"CREATE SCHEMA IF NOT EXISTS {self._database}.{_safe(source)}")
        # Each record is kept whole, as JSON. dbt splits it into columns later.
        self._db.execute(
            f"""CREATE TABLE IF NOT EXISTS {self._table(source, entity)} (
                record JSON NOT NULL,
                _batch_id VARCHAR NOT NULL,
                _run_id VARCHAR NOT NULL,
                _source_file VARCHAR NOT NULL,
                _window_start TIMESTAMPTZ NOT NULL,
                _window_end TIMESTAMPTZ NOT NULL,
                _extracted_at TIMESTAMPTZ NOT NULL,
                _loaded_at TIMESTAMPTZ NOT NULL
            )"""
        )

    def load_batch(self, manifest: Manifest) -> int:
        # A Parquet file says what its columns are, so those tables are made from the file.
        if not any(file.key.endswith(".parquet") for file in manifest.files):
            self.ensure_raw_table(manifest.source, manifest.entity)
        started = time.monotonic()
        try:
            rows = self._replace_batch(manifest, started)
        except Exception:
            self._record_runs("failed", [(manifest, 0)], time.monotonic() - started)
            raise
        log.info(
            "batch loaded",
            extra={
                "source": manifest.source,
                "entity": manifest.entity,
                "run_id": manifest.run_id,
                "window_start": manifest.window_start.isoformat(),
                "window_end": manifest.window_end.isoformat(),
                "rows": rows,
            },
        )
        return rows

    def load_batches(self, manifests: Sequence[Manifest]) -> int:
        """Load many small JSON batches of one entity at once, all or nothing.

        Far quicker than one at a time when there are thousands.
        """
        if not manifests:
            return 0
        # If the same batch is here twice, only the newest attempt counts.
        latest = {m.batch_id: m for m in sorted(manifests, key=lambda m: m.extracted_at)}
        batches = list(latest.values())
        ((source, entity),) = {(m.source, m.entity) for m in batches}
        self.ensure_raw_table(source, entity)
        started = time.monotonic()
        try:
            self._replace_batches(self._table(source, entity), batches, started)
        except Exception:
            failed = [(manifest, 0) for manifest in batches]
            self._record_runs("failed", failed, time.monotonic() - started)
            raise
        rows = sum(manifest.rows for manifest in batches)
        log.info("batches loaded", extra={"source": source, "batches": len(batches), "rows": rows})
        return rows

    def _replace_batches(self, table: str, batches: list[Manifest], started: float) -> None:
        ids = [manifest.batch_id for manifest in batches]
        with tempfile.TemporaryDirectory() as folder:
            files = [
                (manifest, entry, Path(folder) / f"{number}.jsonl.gz")
                for number, (manifest, entry) in enumerate(
                    (manifest, entry) for manifest in batches for entry in manifest.files
                )
            ]
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda file: self._download(file[1], file[2]), files))
            # Says which batch each file belongs to. It stays on this computer.
            columns = ", ".join(f"{name} {kind}" for name, kind in _DETAILS.items())
            self._db.execute(f"CREATE OR REPLACE TEMP TABLE batch_files (path VARCHAR, {columns})")
            now = datetime.now(UTC)
            for m, entry, path in files:
                self._db.execute(
                    "INSERT INTO batch_files VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [str(path), m.batch_id, m.run_id, entry.key]
                    + [m.window_start, m.window_end, m.extracted_at, now],
                )
            self._db.execute("BEGIN TRANSACTION")
            try:
                self._db.execute(f"DELETE FROM {table} WHERE list_contains(?, _batch_id)", [ids])
                if files:
                    self._db.execute(
                        f"""INSERT INTO {table} (record, {", ".join(_DETAILS)})
                            SELECT rows.json, batch_files.* EXCLUDE (path)
                            FROM read_ndjson_objects(?, compression = 'gzip', filename = true) rows
                            JOIN batch_files ON batch_files.path = rows.filename""",
                        [[str(path) for _, _, path in files]],
                    )
                found = self._db.execute(
                    f"""SELECT _batch_id, count(*) FROM {table}
                        WHERE list_contains(?, _batch_id) GROUP BY ALL""",
                    [ids],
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
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def newest_loaded(self, source: str, entity: str) -> datetime | None:
        """When the newest batch that has been loaded was collected."""
        found = self._db.execute(
            f"""SELECT max(extracted_at) FROM {self._database}.ops.ingestion_runs
                WHERE source = ? AND entity = ? AND status = 'loaded'""",
            [source, entity],
        ).fetchone()
        return found[0] if found else None

    def loaded_runs(self, source: str, entity: str) -> set[str]:
        found = self._db.execute(
            f"""SELECT DISTINCT run_id FROM {self._database}.ops.ingestion_runs
                WHERE source = ? AND entity = ? AND status = 'loaded'""",
            [source, entity],
        ).fetchall()
        return {row[0] for row in found}

    def check_batch(self, manifest: Manifest) -> None:
        table = self._table(manifest.source, manifest.entity)
        found = self._db.execute(
            f"SELECT count(*) FROM {table} WHERE _batch_id = ? AND _run_id = ?",
            [manifest.batch_id, manifest.run_id],
        ).fetchone()
        rows = found[0] if found else 0
        if rows != manifest.rows:
            raise ValueError(f"Expected {manifest.rows} rows in {table} but found {rows}")
        log.info("batch checked", extra={"run_id": manifest.run_id, "rows": rows})

    def keep_only(self, manifest: Manifest) -> None:
        """Remove older batches, for lists where only the newest one matters."""
        self._db.execute(
            f"DELETE FROM {self._table(manifest.source, manifest.entity)} WHERE _window_end < ?",
            [manifest.window_end],
        )

    def count_missing(self, source: str, entity: str, keys: str, key: str) -> int:
        """How many IDs we hold that the source no longer lists.

        Rows that changed around the time of the list are left out, because the list
        could have been made just before they were saved.
        """
        found = self._db.execute(
            f"""SELECT count(DISTINCT rows.{_safe(key)}) FROM {self._table(source, entity)} AS rows
                WHERE rows.updated_at < (
                        SELECT max(_extracted_at) - INTERVAL 15 MINUTE
                        FROM {self._table(source, keys)})
                    AND NOT EXISTS (
                        SELECT 1 FROM {self._table(source, keys)} AS listed
                        WHERE listed.{_safe(key)} = rows.{_safe(key)})"""
        ).fetchone()
        return int(found[0]) if found else 0

    def _record_runs(self, status: str, runs: list[tuple[Manifest, int]], seconds: float) -> None:
        """One command for them all, because each one is a trip to the warehouse and back."""
        now = datetime.now(UTC)
        values: list[object] = []
        for manifest, rows in runs:
            row = {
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
            values += row.values()
        # Named, because columns added later are in a different order in older tables.
        names = ", ".join(row)
        marks = ", ".join([f"({', '.join('?' * len(row))})"] * len(runs))
        self._db.execute(f"INSERT INTO {self._runs} ({names}) VALUES {marks}", values)

    def _note_new_columns(self, batches: list[Manifest]) -> None:
        """Compare with every earlier batch. The first batch of a source is never news."""
        source, entity = batches[0].source, batches[0].entity
        found = self._db.execute(
            f"""SELECT DISTINCT unnest(columns) FROM {self._runs}
                WHERE source = ? AND entity = ? AND status = 'loaded'""",
            [source, entity],
        ).fetchall()
        seen = {row[0] for row in found}
        sent = {name for manifest in batches for name in manifest.columns}
        if seen and (new := sorted(sent - seen)):
            log.warning("new columns", extra={"source": source, "entity": entity, "columns": new})
            self.new_columns.setdefault(f"{source}.{entity}", []).extend(new)

    def _replace_batch(self, manifest: Manifest, started: float) -> int:
        table = self._table(manifest.source, manifest.entity)
        with tempfile.TemporaryDirectory() as folder:
            # Fetch everything first, so the transaction below stays short.
            files = [
                (entry, self._download(entry, Path(folder) / f"{number}-{Path(entry.key).name}"))
                for number, entry in enumerate(manifest.files)
            ]
            tables = [path for _, path in files if path.suffix == ".parquet"]
            self._ensure_columns(manifest, tables)
            # All or nothing: if any step fails, the earlier copy is still there.
            self._db.execute("BEGIN TRANSACTION")
            try:
                self._db.execute(f"DELETE FROM {table} WHERE _batch_id = ?", [manifest.batch_id])
                rows = sum(self._insert(table, manifest, entry, path) for entry, path in files)
                self._note_new_columns([manifest])
                self._record_runs("loaded", [(manifest, rows)], time.monotonic() - started)
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return rows

    def _download(self, entry: FileEntry, path: Path) -> Path:
        body = self._s3.get_object(Bucket=self._bucket, Key=entry.key)["Body"].read()
        if hashlib.sha256(body).hexdigest() != entry.sha256:
            raise ValueError(f"File does not match its manifest: {entry.key}")
        path.write_bytes(body)
        return path

    def _ensure_columns(self, manifest: Manifest, paths: list[Path]) -> None:
        """Make the table match its Parquet files. New columns are added, never removed."""
        table = self._table(manifest.source, manifest.entity)
        if not paths:
            return
        self._db.execute(f"CREATE SCHEMA IF NOT EXISTS {self._database}.{_safe(manifest.source)}")
        for path in paths:
            described = self._db.execute(
                "DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]
            ).fetchall()
            wanted = {_safe(row[0]): row[1] for row in described} | _DETAILS
            columns = ", ".join(f"{name} {kind}" for name, kind in wanted.items())
            self._db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({columns})")
            existing = {row[0] for row in self._db.execute(f"DESCRIBE {table}").fetchall()}
            for name in wanted.keys() - existing:
                log.warning("new column", extra={"table": table, "column": name})
                self._db.execute(
                    f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {wanted[name]}"
                )

    def _insert(self, table: str, manifest: Manifest, entry: FileEntry, path: Path) -> int:
        if path.suffix == ".parquet":
            details = ", ".join(f"?::{kind} AS {name}" for name, kind in _DETAILS.items())
            command = f"INSERT INTO {table} BY NAME SELECT *, {details} FROM read_parquet(?)"
        else:
            command = f"""INSERT INTO {table} (record, {", ".join(_DETAILS)})
                SELECT json, ?, ?, ?, ?, ?, ?, ?
                FROM read_ndjson_objects(?, compression = 'gzip')"""
        result = self._db.execute(
            command,
            [
                manifest.batch_id,
                manifest.run_id,
                entry.key,
                manifest.window_start,
                manifest.window_end,
                manifest.extracted_at,
                datetime.now(UTC),
                str(path),
            ],
        ).fetchone()
        rows = int(result[0]) if result else 0
        if rows != entry.rows:
            raise ValueError(f"Loaded {rows} rows but expected {entry.rows}: {entry.key}")
        return rows

    def _table(self, source: str, entity: str) -> str:
        return f"{self._database}.{_safe(source)}.{_safe(entity)}"


def _safe(name: str) -> str:
    """Names can't be passed as values in SQL, so only allow simple ones."""
    if not _SAFE_NAME.fullmatch(name):
        raise ValueError(f"Not safe to use as a name in SQL: {name!r}")
    return name
