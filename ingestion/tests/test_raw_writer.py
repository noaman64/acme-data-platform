import gzip
import hashlib
import json
from datetime import date
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from acme_ingestion.core.manifest import Manifest, make_batch_id
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.windows import daily_windows

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

WINDOW, NEXT_WINDOW = daily_windows(date(2026, 10, 1), date(2026, 10, 3))
FOLDER = "raw/frankfurter/rates/dt=2026-10-01/20261001T000000Z__20261002T000000Z"
RECORDS: list[dict[str, Any]] = [{"quote": "EUR", "rate": 1.15}, {"quote": "CHF", "note": "Zürich"}]


def write(s3: "S3Client", run_id: str, records: list[dict[str, Any]]) -> Manifest:
    writer = RawWriter(s3, BUCKET, code_version="abc123")
    return writer.write("frankfurter", "rates", WINDOW, run_id, records)


def keys(s3: "S3Client") -> list[str]:
    return [item["Key"] for item in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]


def saved_manifest(s3: "S3Client") -> Manifest:
    body = s3.get_object(Bucket=BUCKET, Key=f"{FOLDER}/_manifest.json")["Body"].read()
    return Manifest.model_validate_json(body)


def test_saves_records_unchanged_with_a_matching_manifest(s3: "S3Client") -> None:
    manifest = write(s3, "run1", RECORDS)
    assert saved_manifest(s3) == manifest
    (file,) = manifest.files
    assert file.key == f"{FOLDER}/run=run1/part-00000.jsonl.gz"
    body = s3.get_object(Bucket=BUCKET, Key=file.key)["Body"].read()
    assert [json.loads(line) for line in gzip.decompress(body).splitlines()] == RECORDS
    assert (file.rows, file.bytes) == (2, len(body))
    assert file.sha256 == hashlib.sha256(body).hexdigest()


def test_running_again_replaces_the_manifest_and_keeps_the_batch_id(s3: "S3Client") -> None:
    first = write(s3, "run1", RECORDS)
    second = write(s3, "run2", RECORDS)
    assert saved_manifest(s3) == second
    assert first.batch_id == second.batch_id
    assert first.files[0].sha256 == second.files[0].sha256
    assert len(keys(s3)) == 3  # both attempts, one manifest


def test_no_records_still_writes_a_manifest(s3: "S3Client") -> None:
    assert write(s3, "run1", []).files == []
    assert keys(s3) == [f"{FOLDER}/_manifest.json"]


def test_a_failed_upload_leaves_no_manifest(s3: "S3Client") -> None:
    with patch.object(s3, "put_object", side_effect=OSError("network")), pytest.raises(OSError):
        write(s3, "run1", RECORDS)
    assert keys(s3) == []


def test_unsafe_run_id_is_an_error(s3: "S3Client") -> None:
    with pytest.raises(ValueError, match="folder name"):
        write(s3, "../other", RECORDS)


def test_different_windows_have_different_batch_ids() -> None:
    ids = {make_batch_id("frankfurter", "rates", w) for w in (WINDOW, NEXT_WINDOW)}
    assert len(ids) == 2
