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

    It first waits up to 45 minutes for every hotel's file. If one is still missing, that step
    fails and sends an alert, and the files that did arrive are loaded.
    """,
)
def ingest_epos() -> None:
    # Files take a moment to be accepted after they are sent. Without this, a run that starts
    # just then loads some hotels and not others, and the day's sales look too low.
    @task.sensor(poke_interval=30, timeout=45 * 60, mode="reschedule")
    def wait_for_every_hotel() -> bool:
        from acme_ingestion import jobs

        return not jobs.missing_till_files(datetime.now(UTC))

    # Runs even if a hotel never sent its file, so one broken till can't hold up the rest.
    @task(trigger_rule="all_done")
    def find_new_files() -> list[str]:
        from acme_ingestion import jobs

        return jobs.find_new_till_files(warehouse_secret())

    @task(pool="warehouse_load", outlets=[Asset("raw.epos")])
    def load(manifests: list[str]) -> int:
        """Counts each file's rows before saving, so it needs no separate check."""
        from acme_ingestion import jobs

        return jobs.load_together(manifests, warehouse_secret())

    new_files = find_new_files()
    wait_for_every_hotel() >> new_files
    load(new_files)


ingest_epos()
