"""Sends real till files to the function that scripts/test_lambda.sh started."""

import json
import os
import time
from datetime import UTC, datetime
from typing import Any

import boto3
import httpx
from acme_reference import load_reference
from acme_simulator.tills import Tills

FUNCTION = "http://127.0.0.1:9555/2015-03-31/functions/function/invocations"
BUCKET = "test-lake"


def main() -> None:
    os.environ.pop("AWS_PROFILE", None)
    s3 = boto3.client("s3")
    for attempt in range(30):
        try:
            s3.create_bucket(
                Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "eu-west-2"}
            )
            break
        except Exception:
            if attempt == 29:
                raise
            time.sleep(1)
    topic = boto3.client("sns").create_topic(Name="alerts")["TopicArn"]
    assert topic.endswith(":alerts")

    def arrive(key: str, body: bytes) -> Any:
        s3.put_object(Bucket=BUCKET, Key=key, Body=body)
        record = {"s3": {"bucket": {"name": BUCKET}, "object": {"key": key}}}
        return httpx.post(FUNCTION, json={"Records": [record]}, timeout=60).json()

    # A summer day, which also checks that the function knows UK time.
    start = datetime(2026, 7, 2, tzinfo=UTC)
    tills = Tills(load_reference(), start.date().replace(month=6))
    files = list(tills.files(start, start.replace(day=3)))
    assert len(files) >= 5
    for file in files:
        answer = arrive(f"inbox/epos/{file.hotel}/{file.name}", file.body)
        assert answer is None, answer
        folder = f"raw/epos/check_lines/dt=2026-07-01/{file.hotel}_20260701"
        saved = s3.get_object(Bucket=BUCKET, Key=f"{folder}/_manifest.json")["Body"].read()
        manifest = json.loads(saved)
        assert manifest["window_start"] == "2026-07-01T03:00:00Z"
        assert manifest["files"][0]["rows"] == file.body.count(b"\n") - 1

    assert arrive("inbox/epos/EDI/broken.csv", b"rubbish") is None  # reported, not failed
    saved_files = s3.list_objects_v2(Bucket=BUCKET, Prefix="raw/epos/")["KeyCount"]
    print(f"{len(files)} files accepted, 1 rejected, {saved_files} files saved")


if __name__ == "__main__":
    main()
