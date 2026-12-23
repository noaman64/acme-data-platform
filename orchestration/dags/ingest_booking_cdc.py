"""Copies every change on the booking platform into the warehouse, every hour."""

from datetime import UTC, datetime, timedelta
from typing import Any

from acme_ingestion import alerts
from airflow.sdk import (
    Asset,
    Connection,
    DeadlineAlert,
    DeadlineReference,
    SyncCallback,
    dag,
    task,
)


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


@dag(
    # Half past, so it does not wait behind the front desk's hourly load.
    schedule="30 * * * *",
    start_date=datetime(2026, 12, 23, tzinfo=UTC),
    # Each run reads everything since the last one, so missed runs need no catching up.
    catchup=False,
    # Two runs at once would read the same changes.
    max_active_runs=1,
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=1),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args={
        "owner": "data-platform",
        "retries": 3,
        "retry_delay": timedelta(minutes=1),
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=10),
        "execution_timeout": timedelta(minutes=15),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["ingest", "booking", "cdc"],
    doc_md="""
    ### Hourly booking platform changes

    Debezium records every insert, update and delete as it happens. This copies the ones not
    read yet into `raw_<env>.booking_cdc`.

    The place it has read up to is saved last, after the load has been checked. So if any step
    fails, the next run reads the same changes again and replaces what was loaded.
    """,
)
def ingest_booking_cdc() -> None:
    @task(multiple_outputs=True)
    def extract() -> dict[str, Any]:
        from acme_ingestion import jobs

        manifests, places = jobs.extract_booking_changes()
        return {"manifests": manifests, "places": places}

    @task(pool="warehouse_load")
    def load(manifests: list[str]) -> int:
        from acme_ingestion import jobs

        return jobs.load(manifests, warehouse_token())

    @task
    def validate(manifests: list[str]) -> None:
        from acme_ingestion import jobs

        jobs.validate(manifests, warehouse_token())

    @task(outlets=[Asset("raw.booking_cdc")])
    def save_place(places: dict[str, int]) -> None:
        from acme_ingestion import jobs

        jobs.save_booking_place(places)

    changes = extract()
    (load(changes["manifests"]) >> validate(changes["manifests"]) >> save_place(changes["places"]))


ingest_booking_cdc()
