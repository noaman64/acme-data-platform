"""Alerts when a pipeline step fails or a run takes too long. Airflow calls these."""

import logging
import os
from collections.abc import Sequence
from typing import Any

log = logging.getLogger(__name__)

# Who looks into an alert. Every pipeline has this owner too.
OWNER = "data-platform"

# How serious it is. An error means that data is missing or wrong, so look today. A warning
# means that nothing is broken yet, so look when you have time.
ERROR = "error"
WARNING = "warning"

# The Airflow image and the Lambda function know which repository they came from. Without that,
# alerts name the runbook's place in the repository instead of linking to it.
_REPOSITORY = os.environ.get("REPOSITORY_URL", "")
RUNBOOKS = f"{_REPOSITORY}/blob/main/docs/runbooks" if _REPOSITORY else "docs/runbooks"


def task_failed(context: Any) -> None:
    """Called once a step has used up all its tries."""
    task = context["ti"]
    # The error itself is left out, in case its text holds something private.
    send(
        f"{task.dag_id}.{task.task_id} failed",
        {
            "Severity": ERROR,
            "Runbook": f"{RUNBOOKS}/failed-pipeline.md",
            "Pipeline": task.dag_id,
            "Step": task.task_id,
            "Run": task.run_id,
            "Log": task.log_url,
        },
    )


def run_late(context: Any) -> None:
    """Called when a run has not finished by its deadline."""
    run = context["dag_run"]
    send(
        f"{run['dag_id']} is late",
        {
            "Severity": WARNING,
            "Runbook": f"{RUNBOOKS}/late-pipeline.md",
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
    send(
        f"New column in {table}",
        {
            "Severity": WARNING,
            "Runbook": f"{RUNBOOKS}/new-source.md",
            "Table": table,
            "Columns": ", ".join(columns),
        },
    )


def compose(env: str, title: str, details: dict[str, str]) -> tuple[str, str]:
    """An alert's subject and message."""
    # Every alert has these three lines, even if whoever sends it forgets them. The list of
    # runbooks is where to start when an alert has no runbook of its own.
    usual = {"Severity": WARNING, "Owner": OWNER, "Runbook": f"{RUNBOOKS}/README.md"}
    lines = {"Environment": env, **usual, **details}
    # AWS refuses subjects longer than 100 characters.
    subject = f"[{env.upper()}] {lines['Severity'].capitalize()}: {title}"[:100]
    return subject, "\n".join(f"{name}: {value}" for name, value in lines.items())


def send(title: str, details: dict[str, str]) -> None:
    """Send to the environment's AWS alerts topic. In dev, only write to the log."""
    # Imported here because pipeline files import this one, and must load quickly.
    import boto3

    from acme_ingestion.core.settings import Settings
    from acme_ingestion.jobs import read_setting

    settings = Settings()
    subject, message = compose(settings.acme_env, title, details)
    log.warning("ALERT %s\n%s", subject, message)
    if settings.acme_env == "dev":
        return
    sns = boto3.client("sns", region_name=settings.aws_region)
    sns.publish(
        TopicArn=read_setting(settings, "alerts_topic_arn"), Subject=subject, Message=message
    )


def tables_late(reasons: dict[str, str]) -> None:
    """Called when tables were not updated by their target time. One alert covers them all."""
    send(
        f"{len(reasons)} table(s) not updated on time",
        {"Severity": ERROR, "Runbook": f"{RUNBOOKS}/late-tables.md", **reasons},
    )


def files_kept_too_long(folders: dict[str, str]) -> None:
    """Called when S3 still holds files that should have been deleted by now."""
    send(
        f"Old files not deleted from {len(folders)} S3 folder(s)",
        {"Severity": WARNING, "Runbook": f"{RUNBOOKS}/old-files.md", **folders},
    )
