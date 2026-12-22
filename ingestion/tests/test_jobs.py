from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from acme_ingestion import jobs

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


def test_saves_only_the_dbt_files_that_exist(
    s3: "S3Client", tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setattr(jobs, "read_setting", lambda settings, name: BUCKET)
    (tmp_path / "run_results.json").write_text("{}")
    (tmp_path / "secrets.txt").write_text("not for S3")
    assert jobs.save_dbt_results(tmp_path, "run1/model") == ["dbt/run1/model/run_results.json"]
    assert s3.list_objects_v2(Bucket=BUCKET)["KeyCount"] == 1
