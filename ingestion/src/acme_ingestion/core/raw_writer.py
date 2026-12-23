"""Saves records to S3 as they arrived, then writes the manifest."""

import gzip
import hashlib
import io
import json
import logging
import re
import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from acme_ingestion.core.manifest import FileEntry, Manifest, make_batch_id
from acme_ingestion.core.windows import Batch

if TYPE_CHECKING:
    import pyarrow as pa
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")


class RawWriter:
    def __init__(self, s3: "S3Client", bucket: str, *, code_version: str) -> None:
        self._s3 = s3
        self._bucket = bucket
        self._code_version = code_version
        self._rejected: dict[tuple[str, str, str], int] = {}
        # Each batch's time is counted from the end of the one before it.
        self._last_finished = time.monotonic()

    def write(
        self,
        source: str,
        entity: str,
        window: Batch,
        run_id: str,
        records: Iterable[Mapping[str, Any]],
        *,
        inside: str | None = None,
    ) -> Manifest:
        """Save records as lines of JSON. If the source wraps each one, inside says in what."""
        records = list(records)
        folder = _folder("raw", source, entity, window)
        files = self._put_lines(f"{folder}/run={_safe(run_id)}/part-00000.jsonl.gz", records)
        rows = [record[inside] or {} for record in records] if inside else records
        columns = sorted({name for row in rows for name in row})
        return self._finish(source, entity, window, run_id, files, columns)

    def write_table(
        self, source: str, entity: str, window: Batch, run_id: str, table: "pa.Table"
    ) -> Manifest:
        """Save a table as Parquet, which keeps each column's exact type.

        An empty table is saved too, because the file still says what the columns are.
        """
        # Imported here because only some sources need it.
        import pyarrow.parquet as pq

        buffer = io.BytesIO()
        pq.write_table(table, buffer, compression="zstd")
        folder = _folder("raw", source, entity, window)
        key = f"{folder}/run={_safe(run_id)}/part-00000.parquet"
        file = self._put_file(key, buffer.getvalue(), table.num_rows)
        columns = sorted(table.column_names)
        return self._finish(source, entity, window, run_id, [file], columns)

    def _finish(
        self,
        source: str,
        entity: str,
        window: Batch,
        run_id: str,
        files: list[FileEntry],
        columns: list[str],
    ) -> Manifest:
        now = time.monotonic()
        seconds, self._last_finished = now - self._last_finished, now
        manifest = Manifest(
            source=source,
            entity=entity,
            window_start=window.start,
            window_end=window.end,
            batch_id=make_batch_id(source, entity, window),
            run_id=run_id,
            extracted_at=datetime.now(UTC),
            code_version=self._code_version,
            files=files,
            label=window.label,
            rows_rejected=self._rejected.pop((source, entity, window.label), 0),
            extract_seconds=round(seconds, 3),
            columns=columns,
        )
        # Last on purpose: if anything above fails, the batch is never loaded.
        self._s3.put_object(
            Bucket=self._bucket,
            Key=manifest_key(source, entity, window),
            Body=manifest.model_dump_json(indent=2).encode(),
            ContentType="application/json",
        )
        log.info(
            "batch written",
            extra={
                "source": source,
                "entity": entity,
                "run_id": run_id,
                "window_start": window.start.isoformat(),
                "window_end": window.end.isoformat(),
                "rows": manifest.rows,
                "bytes": sum(file.bytes for file in files),
            },
        )
        return manifest

    def write_rejected(
        self,
        source: str,
        entity: str,
        window: Batch,
        run_id: str,
        rejected: Iterable[Mapping[str, Any]],
    ) -> None:
        """Keep rejected records, with the reasons, in quarantine/. They are never loaded.

        Call this before write, so that the manifest can say how many there were.
        """
        folder = _folder("quarantine", source, entity, window)
        key = f"{folder}/run={_safe(run_id)}/part-00000.jsonl.gz"
        for file in self._put_lines(key, rejected):
            self._rejected[source, entity, window.label] = file.rows
            log.warning("records rejected", extra={"key": file.key, "rows": file.rows})

    def _put_lines(self, key: str, records: Iterable[Mapping[str, Any]]) -> list[FileEntry]:
        """Save one record per line, compressed. No records means no file."""
        lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records]
        if not lines:
            return []
        # mtime=0 leaves the time out, so the same records give the same file.
        body = gzip.compress(("\n".join(lines) + "\n").encode(), mtime=0)
        return [self._put_file(key, body, len(lines))]

    def _put_file(self, key: str, body: bytes, rows: int) -> FileEntry:
        self._s3.put_object(Bucket=self._bucket, Key=key, Body=body)
        return FileEntry(
            key=key, rows=rows, bytes=len(body), sha256=hashlib.sha256(body).hexdigest()
        )


def manifest_key(source: str, entity: str, window: Batch) -> str:
    return f"{_folder('raw', source, entity, window)}/_manifest.json"


def read_manifest(s3: "S3Client", bucket: str, key: str) -> Manifest:
    """Fails if there is no manifest, which means the batch was never finished."""
    return Manifest.model_validate_json(s3.get_object(Bucket=bucket, Key=key)["Body"].read())


def _folder(area: str, source: str, entity: str, window: Batch) -> str:
    day = f"dt={window.start:%Y-%m-%d}"
    return f"{area}/{_safe(source)}/{_safe(entity)}/{day}/{window.label}"


def _safe(name: str) -> str:
    if not _SAFE_NAME.fullmatch(name):
        raise ValueError(f"Not safe to use in a folder name: {name!r}")
    return name
