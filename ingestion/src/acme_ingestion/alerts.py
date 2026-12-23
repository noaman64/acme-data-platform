"""Alerts when a pipeline step fails or a run takes too long. Airflow calls these."""

import logging
from collections.abc import Sequence
from typing import Any

log = logging.getLogger(__name__)


def task_failed(context: Any) -> None:
    """Called once a step has used up all its tries."""
    task = context["ti"]
    # The error itself is left out, in case its text holds something private.
    send(
        f"{task.dag_id}.{task.task_id} failed",
        {"Pipeline": task.dag_id, "Step": task.task_id, "Run": task.run_id, "Log": task.log_url},
    )


def run_late(context: Any) -> None:
    """Called when a run has not finished by its deadline."""
    run = context["dag_run"]
    send(
        f"{run['dag_id']} is late",
        {
            "Pipeline": run["dag_id"],
            "Run": run["dag_run_id"],
            "Should have finished by": str(context["deadline"]["deadline_time"]),
        },
    )


def new_columns(table: str, columns: Sequence[str]) -> None:
    """Called the first time a source sends a column we have never seen.

    Loading carries on, because raw tables keep everything. Someone must decide whether the
    dbt models should use it.
    """
    send(f"New column in {table}", {"Table": table, "Columns": ", ".join(columns)})


def send(title: str, details: dict[str, str]) -> None:
    """Send to the environment's AWS alerts topic. In dev, only write to the log."""
    # Imported here because pipeline files import this one, and must load quickly.
    import boto3

    from acme_ingestion.core.settings import Settings
    from acme_ingestion.jobs import read_setting

    settings = Settings()
    # AWS refuses subjects longer than 100 characters.
    subject = f"[{settings.acme_env.upper()}] {title}"[:100]
    lines = {"Environment": settings.acme_env, **details}
    message = "\n".join(f"{name}: {value}" for name, value in lines.items())
    log.warning("ALERT %s\n%s", subject, message)
    if settings.acme_env == "dev":
        return
    sns = boto3.client("sns", region_name=settings.aws_region)
    sns.publish(
        TopicArn=read_setting(settings, "alerts_topic_arn"), Subject=subject, Message=message
    )
