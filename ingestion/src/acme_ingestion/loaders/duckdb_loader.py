"""Loads batches into DuckDB, either on this computer or hosted by MotherDuck."""

import hashlib
import logging
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb

from acme_ingestion.core.manifest import FileEntry, Manifest

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)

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
        self._db.execute(f"CREATE SCHEMA IF NOT EXISTS {self._database}.ops")
        self._db.execute(
            f"""CREATE TABLE IF NOT EXISTS {self._database}.ops.ingestion_runs (
                source VARCHAR NOT NULL,
                entity VARCHAR NOT NULL,
                batch_id VARCHAR NOT NULL,
                run_id VARCHAR NOT NULL,
                window_start TIMESTAMPTZ NOT NULL,
                window_end TIMESTAMPTZ NOT NULL,
                status VARCHAR NOT NULL,
                rows_extracted BIGINT NOT NULL,
                rows_loaded BIGINT NOT NULL,
                bytes BIGINT NOT NULL,
                code_version VARCHAR NOT NULL,
                extracted_at TIMESTAMPTZ NOT NULL,
                recorded_at TIMESTAMPTZ NOT NULL
            )"""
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
        self.ensure_raw_table(manifest.source, manifest.entity)
        try:
            rows = self._replace_batch(manifest)
        except Exception:
            self.record_run(manifest, "failed", 0)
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

    def record_run(self, manifest: Manifest, status: str, rows: int) -> None:
        self._db.execute(
            f"INSERT INTO {self._database}.ops.ingestion_runs "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                manifest.source,
                manifest.entity,
                manifest.batch_id,
                manifest.run_id,
                manifest.window_start,
                manifest.window_end,
                status,
                manifest.rows,
                rows,
                sum(file.bytes for file in manifest.files),
                manifest.code_version,
                manifest.extracted_at,
                datetime.now(UTC),
            ],
        )

    def _replace_batch(self, manifest: Manifest) -> int:
        table = self._table(manifest.source, manifest.entity)
        with tempfile.TemporaryDirectory() as folder:
            # Fetch everything first, so the transaction below stays short.
            files = [
                (entry, self._download(entry, Path(folder) / f"{number}.jsonl.gz"))
                for number, entry in enumerate(manifest.files)
            ]
            # All or nothing: if any step fails, the earlier copy is still there.
            self._db.execute("BEGIN TRANSACTION")
            try:
                self._db.execute(f"DELETE FROM {table} WHERE _batch_id = ?", [manifest.batch_id])
                rows = sum(self._insert(table, manifest, entry, path) for entry, path in files)
                self.record_run(manifest, "loaded", rows)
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

    def _insert(self, table: str, manifest: Manifest, entry: FileEntry, path: Path) -> int:
        result = self._db.execute(
            f"""INSERT INTO {table}
                SELECT json, ?, ?, ?, ?, ?, ?, ?
                FROM read_ndjson_objects(?, compression = 'gzip')""",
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
