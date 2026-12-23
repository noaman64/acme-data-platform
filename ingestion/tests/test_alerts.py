import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from acme_ingestion import alerts
from moto import mock_aws

FAILED = {
    "ti": SimpleNamespace(
        dag_id="ingest_frankfurter",
        task_id="load",
        run_id="run1",
        log_url="http://localhost:8080/log",
    ),
    "exception": ValueError("something private"),
}
LATE = {
    "dag_run": {"dag_id": "transform_dbt", "dag_run_id": "run2"},
    "deadline": {"id": "1", "deadline_time": "2026-12-23 07:00:00+00:00"},
}


@pytest.fixture(autouse=True)
def pretend_login(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")


def sent_messages(monkeypatch: pytest.MonkeyPatch, env: str, alert: Any, context: Any) -> list[Any]:
    """Send an alert to a pretend topic, and return what a subscriber would receive."""
    monkeypatch.setenv("ACME_ENV", env)
    with mock_aws():
        sns = boto3.client("sns", region_name="eu-west-2")
        sqs = boto3.client("sqs", region_name="eu-west-2")
        topic = sns.create_topic(Name="alerts")["TopicArn"]
        queue = sqs.create_queue(QueueName="inbox")["QueueUrl"]
        queue_arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=queue_arn["Attributes"]["QueueArn"])
        boto3.client("ssm", region_name="eu-west-2").put_parameter(
            Name=f"/acme-dp/{env}/config/alerts_topic_arn", Value=topic, Type="String"
        )
        alert(context)
        received = sqs.receive_message(QueueUrl=queue, MaxNumberOfMessages=10)
        return [json.loads(message["Body"]) for message in received.get("Messages", [])]


def test_failure_says_what_broke_and_where(monkeypatch: pytest.MonkeyPatch) -> None:
    [message] = sent_messages(monkeypatch, "prod", alerts.task_failed, FAILED)
    assert message["Subject"] == "[PROD] Error: ingest_frankfurter.load failed"
    for detail in ("prod", "ingest_frankfurter", "load", "run1", "http://localhost:8080/log"):
        assert detail in message["Message"]
    assert "something private" not in message["Message"]


def test_late_run_says_when_it_was_due(monkeypatch: pytest.MonkeyPatch) -> None:
    [message] = sent_messages(monkeypatch, "uat", alerts.run_late, LATE)
    assert message["Subject"] == "[UAT] Warning: transform_dbt is late"
    assert "run2" in message["Message"]
    assert "2026-12-23 07:00" in message["Message"]


def test_dev_only_writes_to_the_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    assert sent_messages(monkeypatch, "dev", alerts.task_failed, FAILED) == []
    assert "[DEV] Error: ingest_frankfurter.load failed" in caplog.text


def test_long_names_are_shortened(monkeypatch: pytest.MonkeyPatch) -> None:
    long = {"ti": SimpleNamespace(dag_id="d" * 90, task_id="t" * 90, run_id="r", log_url="u")}
    [message] = sent_messages(monkeypatch, "prod", alerts.task_failed, long)
    assert len(message["Subject"]) == 100


EVERY_ALERT = [
    (alerts.task_failed, FAILED),
    (alerts.run_late, LATE),
    (lambda columns: alerts.new_columns("pms.guests", columns), ["nickname"]),
    (alerts.tables_late, {"fct_bookings": "not updated"}),
    (alerts.files_kept_too_long, {"exports/": "2 file(s) older than the limit of 30 days"}),
    # An alert that gives no severity, owner or runbook of its own.
    (lambda details: alerts.send("Something new", details), {"Table": "rates"}),
]


@pytest.mark.parametrize(("alert", "context"), EVERY_ALERT)
def test_every_alert_says_how_serious_it_is_and_what_to_do(
    monkeypatch: pytest.MonkeyPatch, alert: Any, context: Any
) -> None:
    [message] = sent_messages(monkeypatch, "prod", alert, context)
    lines = dict(line.split(": ", 1) for line in message["Message"].splitlines())
    assert lines["Severity"] in (alerts.ERROR, alerts.WARNING)
    assert lines["Owner"] == "data-platform"
    folder, name = lines["Runbook"].rsplit("/", 1)
    assert folder == alerts.RUNBOOKS
    assert (Path(__file__).parents[2] / "docs/runbooks" / name).is_file()


def test_late_tables_are_reported_together(monkeypatch: pytest.MonkeyPatch) -> None:
    reasons = {"dim_guests": "updated late", "fct_bookings": "not updated"}
    [message] = sent_messages(monkeypatch, "prod", alerts.tables_late, reasons)
    assert message["Subject"] == "[PROD] Error: 2 table(s) not updated on time"
    assert "dim_guests: updated late\nfct_bookings: not updated" in message["Message"]
