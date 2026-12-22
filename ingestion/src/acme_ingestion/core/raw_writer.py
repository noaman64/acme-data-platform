"""Saves records to S3 as they arrived, then writes the manifest."""

import gzip
import hashlib
import json
import logging
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from acme_ingestion.core.manifest import FileEntry, Manifest, make_batch_id
from acme_ingestion.core.windows import Window

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

log = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")


class RawWriter:
    def __init__(self, s3: "S3Client", bucket: str, *, code_version: str) -> None:
        self._s3 = s3
        self._bucket = bucket
        self._code_version = code_version

    def write(
        self,
        source: str,
        entity: str,
        window: Window,
        run_id: str,
        records: Iterable[Mapping[str, Any]],
    ) -> Manifest:
        folder = _folder("raw", source, entity, window, run_id)
        files = self._put_lines(f"{folder}/run={run_id}/part-00000.jsonl.gz", records)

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
        )
        # Last on purpose: if anything above fails, the batch is never loaded.
        self._s3.put_object(
            Bucket=self._bucket,
            Key=f"{folder}/_manifest.json",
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
        window: Window,
        run_id: str,
        rejected: Iterable[Mapping[str, Any]],
    ) -> None:
        """Keep rejected records, with the reasons, in quarantine/. They are never loaded."""
        folder = _folder("quarantine", source, entity, window, run_id)
        for file in self._put_lines(f"{folder}/run={run_id}/part-00000.jsonl.gz", rejected):
            log.warning("records rejected", extra={"key": file.key, "rows": file.rows})

    def _put_lines(self, key: str, records: Iterable[Mapping[str, Any]]) -> list[FileEntry]:
        """Save one record per line, compressed. No records means no file."""
        lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records]
        if not lines:
            return []
        # mtime=0 leaves the time out, so the same records give the same file.
        body = gzip.compress(("\n".join(lines) + "\n").encode(), mtime=0)
        self._s3.put_object(Bucket=self._bucket, Key=key, Body=body)
        digest = hashlib.sha256(body).hexdigest()
        return [FileEntry(key=key, rows=len(lines), bytes=len(body), sha256=digest)]


def _folder(area: str, source: str, entity: str, window: Window, run_id: str) -> str:
    for name in (source, entity, run_id):
        if not _SAFE_NAME.fullmatch(name):
            raise ValueError(f"Not safe to use in a folder name: {name!r}")
    return f"{area}/{source}/{entity}/dt={window.start:%Y-%m-%d}/{window.label}"
