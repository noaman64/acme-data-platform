"""Checks that S3 deletes old files when it should. It never deletes anything itself.

S3 deletes them using lifecycle rules. Airflow's login can't read those rules, so this looks
at what they should have done: no file may be much older than its folder's limit.
"""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, NamedTuple

import boto3

from acme_ingestion.core.settings import Settings
from acme_ingestion.jobs import read_setting

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class Limit(NamedTuple):
    bucket: str  # the setting that holds the bucket's name
    folder: str
    days: int


LIMITS = [
    Limit("lake_bucket", "quarantine/", 30),
    Limit("lake_bucket", "inbox/", 30),
    # These two can hold guests' details.
    Limit("artifacts_bucket", "athena/", 7),
    Limit("artifacts_bucket", "exports/", 30),
    Limit("artifacts_bucket", "dbt/", 30),
    Limit("artifacts_bucket", "airflow-logs/", 90),
]
# Only dev deletes raw files. uat and prod keep them.
DEV_LIMITS = [Limit("lake_bucket", "raw/", 30)]

# S3 deletes files in the background, up to a few days after they reach their limit.
SPARE_DAYS = 3


def find_old_files() -> dict[str, str]:
    """The folders that hold files past their limit, and what was found in each."""
    settings = Settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    limits = LIMITS + (DEV_LIMITS if settings.acme_env == "dev" else [])
    now = datetime.now(UTC)
    found = {}
    for limit in limits:
        problem = check_folder(s3, read_setting(settings, limit.bucket), limit, now)
        if problem:
            found[limit.folder] = problem
    return found


def check_folder(s3: "S3Client", bucket: str, limit: Limit, now: datetime) -> str | None:
    """Describe the files that are too old, or return nothing if all is well."""
    oldest_allowed = now - timedelta(days=limit.days + SPARE_DAYS)
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=limit.folder)
    old = [
        item["LastModified"]
        for page in pages
        for item in page.get("Contents", [])
        if item["LastModified"] < oldest_allowed
    ]
    if not old:
        return None
    return (
        f"{len(old)} file(s) older than the limit of {limit.days} days, "
        f"the oldest from {min(old):%d %B %Y}"
    )
