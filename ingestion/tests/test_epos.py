import json
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import boto3
import duckdb
import pytest
from acme_ingestion import jobs
from acme_ingestion.core.manifest import Manifest
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.core.windows import TillDay
from acme_ingestion.lambdas import till_inbox
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources import epos
from acme_reference import load_reference

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

HEADER = (
    "outlet,trading_day,check_no,line_no,opened_at,closed_at,covers,item_code,item,"
    "quantity,amount_pence,payment,room_no,loyalty_no"
)
KEY = "inbox/epos/EDI/EDI_20261222.csv"


def line(number: int = 1, day: str = "2026-12-22", outlet: str = "EDI-B1", pence: Any = 560) -> str:
    times = "2026-12-22 21:00:00,2026-12-22 21:40:00"
    return f"{outlet},{day},{number},1,{times},2,D101,Pint of bitter,1,{pence},card,,"


def accept(s3: "S3Client", *lines: str, key: str = KEY, run_id: str = "run1") -> Manifest:
    s3.put_object(Bucket=BUCKET, Key=key, Body="\r\n".join(lines).encode())
    writer = RawWriter(s3, BUCKET, code_version="test")
    return epos.accept_file(s3, BUCKET, key, writer, run_id)


def keys(s3: "S3Client", prefix: str) -> list[str]:
    found = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("Contents", [])
    return [item["Key"] for item in found]


@pytest.fixture
def loader(s3: "S3Client") -> DuckDBLoader:
    db = duckdb.connect()
    db.execute("ATTACH ':memory:' AS raw_test")
    return DuckDBLoader(db, "raw_test", s3, BUCKET)


def loaded(loader: DuckDBLoader) -> list[Any]:
    return loader._db.execute(
        """SELECT (record->>'check_no')::INT, record->>'amount_pence', _run_id
            FROM raw_test.epos.check_lines ORDER BY ALL"""
    ).fetchall()


def test_trading_day_follows_the_clocks() -> None:
    summer = TillDay("EDI", date(2026, 7, 1))
    assert summer.start == datetime(2026, 7, 1, 3, tzinfo=UTC)
    # The clocks go back during this trading day, so it lasts 25 hours.
    long_day = TillDay("EDI", date(2026, 10, 24))
    assert (long_day.end - long_day.start).total_seconds() == 25 * 3600


def test_a_good_file_is_saved_as_text(s3: "S3Client") -> None:
    manifest = accept(s3, HEADER, line())
    folder = "raw/epos/check_lines/dt=2026-12-22/EDI_20261222"
    assert manifest.files[0].key == f"{folder}/run=run1/part-00000.jsonl.gz"
    assert keys(s3, "quarantine/") == []


def test_a_repeated_or_corrected_file_replaces_the_first(
    s3: "S3Client", loader: DuckDBLoader
) -> None:
    first = accept(s3, HEADER, line(1), line(2))
    other_name = "inbox/epos/EDI/EDI_20261222_resend.csv"
    second = accept(s3, HEADER, line(1), line(2, pence=999), key=other_name, run_id="run2")
    loader.load_batches([first])
    loader.load_batches([second])
    assert loaded(loader) == [(1, "560", "run2"), (2, "999", "run2")]
    # Even if both are waiting at once, only the newest is loaded.
    loader.load_batches([second, first])
    assert loaded(loader) == [(1, "560", "run2"), (2, "999", "run2")]


@pytest.mark.parametrize(
    ("lines", "reason"),
    [
        ([HEADER], "no rows"),
        ([HEADER.replace("covers,", ""), line()], "missing: covers"),
        ([HEADER, line(), line()[:40]], "wrong number"),
        ([HEADER, line(), line(day="2026-12-21")], "one valid trading day"),
        ([HEADER, line(day="yesterday")], "one valid trading day"),
        ([HEADER, line(), line(2, pence="lots")], "1 of 2"),
        ([HEADER, line(outlet="YRK-B1")], "1 of 1"),
    ],
)
def test_unusable_files_are_rejected(s3: "S3Client", lines: list[str], reason: str) -> None:
    with pytest.raises(epos.RejectedFileError, match=reason):
        accept(s3, *lines)
    assert keys(s3, "raw/") == []


def test_a_few_bad_rows_are_set_aside(s3: "S3Client") -> None:
    rows = [line(number) for number in range(1, 20)]
    manifest = accept(s3, HEADER, *rows, line(20, pence="lots"))
    assert manifest.rows == 19
    assert len(keys(s3, "quarantine/epos/")) == 1


def test_a_new_column_does_not_stop_loading(
    s3: "S3Client", caplog: pytest.LogCaptureFixture
) -> None:
    assert accept(s3, f"{HEADER},tip_pence", f"{line()},100").rows == 1
    assert "new columns" in caplog.text


def test_only_a_hotels_own_folder_is_accepted(s3: "S3Client") -> None:
    with pytest.raises(epos.RejectedFileError, match="own folder"):
        accept(s3, HEADER, line(), key="inbox/epos/loose.csv")


def test_the_function_handles_awkward_names_and_reports_rejections(
    s3: "S3Client", monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    topic = boto3.client("sns").create_topic(Name="alerts")["TopicArn"]
    sqs = boto3.client("sqs")
    queue = sqs.create_queue(QueueName="alerts")["QueueUrl"]
    address = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]
    boto3.client("sns").subscribe(TopicArn=topic, Protocol="sqs", Endpoint=address["QueueArn"])
    monkeypatch.setenv("ALERTS_TOPIC_ARN", topic)
    monkeypatch.setenv("CODE_VERSION", "test")
    monkeypatch.setenv("ACME_ENV", "dev")
    body = f"{HEADER}\n{line()}".encode()
    s3.put_object(Bucket=BUCKET, Key="inbox/epos/EDI/copy (1).csv", Body=body)

    def arrived(key: str) -> dict[str, Any]:
        return {"Records": [{"s3": {"bucket": {"name": BUCKET}, "object": {"key": key}}}]}

    with patch("boto3.client", wraps=boto3.client) as client:
        till_inbox.handler(arrived("inbox/epos/EDI/copy+%281%29.csv"), None)
        assert [call.args[0] for call in client.call_args_list] == ["s3"]
    assert len(keys(s3, "raw/epos/")) == 2
    s3.put_object(Bucket=BUCKET, Key=KEY, Body=b"rubbish")
    with patch("boto3.client", wraps=boto3.client) as client:
        till_inbox.handler(arrived(KEY), None)  # reported, so it does not fail
        assert [call.args[0] for call in client.call_args_list] == ["s3", "sns"]
    [alert] = sqs.receive_message(QueueUrl=queue)["Messages"]
    message = json.loads(alert["Body"])
    assert message["Subject"] == "[DEV] Warning: Till file rejected"
    for line_wanted in (f"File: {KEY}", "Reason: ", "Severity: warning", "Runbook: docs/runbooks/"):
        assert line_wanted in message["Message"]


def test_a_failed_group_loads_nothing(s3: "S3Client", loader: DuckDBLoader) -> None:
    good = accept(s3, HEADER, line())
    loader.load_batches([good])
    wrong = good.files[0].model_copy(update={"rows": 5})
    bad = good.model_copy(update={"files": [wrong], "run_id": "run2"})
    with pytest.raises(ValueError, match="expected 5"):
        loader.load_batches([bad])
    assert loaded(loader) == [(1, "560", "run1")]
    statuses = loader._db.execute("SELECT status FROM raw_test.ops.ingestion_runs").fetchall()
    assert statuses == [("loaded",), ("failed",)]


def test_late_files_are_found_and_each_is_loaded_once(
    s3: "S3Client", monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setattr(jobs, "read_setting", lambda settings, name: BUCKET)
    real_connect = duckdb.connect

    def connect(*_: Any, **__: Any) -> duckdb.DuckDBPyConnection:
        db = real_connect()
        db.execute(f"ATTACH IF NOT EXISTS '{tmp_path / 'raw.duckdb'}' AS raw_dev")
        return db

    monkeypatch.setattr("duckdb.connect", connect)
    accept(s3, HEADER, line())
    found = jobs.find_new_till_files("")
    assert jobs.load_together(found, "") == 1
    assert jobs.find_new_till_files("") == []
    late = line(day="2026-12-19").replace("2026-12-22 ", "2026-12-19 ")
    accept(s3, HEADER, late, key="inbox/epos/EDI/EDI_20261219.csv", run_id="run2")
    (found_key,) = jobs.find_new_till_files("")
    assert "dt=2026-12-19" in found_key
    assert (
        json.loads(s3.get_object(Bucket=BUCKET, Key=found_key)["Body"].read())["run_id"] == "run2"
    )


def test_hotels_without_a_file_for_the_last_trading_day_are_listed(
    s3: "S3Client", monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setattr(jobs, "read_setting", lambda settings, name: BUCKET)
    accept(s3, HEADER, line())
    everyone = {hotel.code for hotel in load_reference().hotels}
    # The trading day of the 22nd ended at 4am on the 23rd.
    after = datetime(2026, 12, 23, 4, 30, tzinfo=UTC)
    assert set(jobs.missing_till_files(after)) == everyone - {"EDI"}
    before = datetime(2026, 12, 23, 3, 30, tzinfo=UTC)
    assert set(jobs.missing_till_files(before)) == everyone
