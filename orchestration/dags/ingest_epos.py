"""Loads till files into the warehouse, once a day."""

from datetime import UTC, datetime, timedelta

from acme_ingestion import alerts
from acme_ingestion.logins import warehouse_secret
from airflow.sdk import (
    Asset,
    DeadlineAlert,
    DeadlineReference,
    SyncCallback,
    dag,
    task,
)


@dag(
    # The tills send their files at 4am UK time.
    schedule="15 6 * * *",
    start_date=datetime(2026, 12, 23, tzinfo=UTC),
    # Each run loads everything that has arrived since the last one.
    catchup=False,
    max_active_runs=1,
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=6),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args={
        "owner": "data-platform",
        "retries": 3,
        "retry_delay": timedelta(minutes=1),
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=10),
        "execution_timeout": timedelta(minutes=30),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["ingest", "epos"],
    doc_md="""
    ### Daily till sales

    Each hotel's tills send one file per trading day to S3, where a Lambda function checks it.
    This loads the files accepted since the last run into `raw_<env>.epos`.

    It goes by when a file was accepted, not by its trading day, so files that arrive days late
    are loaded too. A file that is sent again replaces the earlier one.
    """,
)
def ingest_epos() -> None:
    @task
    def find_new_files() -> list[str]:
        from acme_ingestion import jobs

        return jobs.find_new_till_files(warehouse_secret())

    @task(pool="warehouse_load", outlets=[Asset("raw.epos")])
    def load(manifests: list[str]) -> int:
        """Counts each file's rows before saving, so it needs no separate check."""
        from acme_ingestion import jobs

        return jobs.load_together(manifests, warehouse_secret())

    load(find_new_files())


ingest_epos()
