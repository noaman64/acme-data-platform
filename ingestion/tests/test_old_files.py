from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from acme_ingestion import old_files
from acme_ingestion.old_files import Limit

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

EXPORTS = Limit("artifacts_bucket", "exports/", 30)


@pytest.mark.parametrize(("age", "is_reported"), [(30, False), (32, False), (34, True)])
def test_reports_files_past_their_limit(s3: "S3Client", age: int, is_reported: bool) -> None:
    """A few spare days, because S3 doesn't delete files the moment they reach the limit."""
    s3.put_object(Bucket=BUCKET, Key="exports/list.csv", Body=b"")
    s3.put_object(Bucket=BUCKET, Key="elsewhere/list.csv", Body=b"")
    # The pretend S3 dates files now, so move the clock instead.
    later = datetime.now(UTC) + timedelta(days=age)
    problem = old_files.check_folder(s3, BUCKET, EXPORTS, later)
    assert bool(problem) == is_reported
    if problem:
        assert problem.startswith("1 file(s) older than the limit of 30 days")
    assert s3.list_objects_v2(Bucket=BUCKET)["KeyCount"] == 2, "it must never delete anything"


@pytest.mark.parametrize(("env", "checks_raw"), [("dev", True), ("uat", False), ("prod", False)])
def test_raw_files_only_have_a_limit_in_dev(
    s3: "S3Client", monkeypatch: pytest.MonkeyPatch, env: str, checks_raw: bool
) -> None:
    monkeypatch.setenv("ACME_ENV", env)
    monkeypatch.setattr(old_files, "read_setting", lambda settings, name: BUCKET)
    monkeypatch.setattr(old_files, "SPARE_DAYS", -100)  # so that a new file counts as old
    for folder in ("raw/", "exports/"):
        s3.put_object(Bucket=BUCKET, Key=f"{folder}file", Body=b"")
    assert set(old_files.find_old_files()) == ({"raw/", "exports/"} if checks_raw else {"exports/"})
