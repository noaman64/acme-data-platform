"""Collects the day's exchange rates and loads them into the warehouse."""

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
from airflow.timetables.interval import CronDataIntervalTimetable

# Marked as updated at the end, so pipelines that need this data know to run.
RATES = Asset("raw.frankfurter.rates")


@dag(
    # Each run covers one day, midnight to midnight UTC, and starts when that day is over.
    # A plain "0 0 * * *" would not give runs a period to cover in Airflow 3.
    schedule=CronDataIntervalTimetable("0 0 * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 20, tzinfo=UTC),
    # Also run any days missed while Airflow was off.
    catchup=True,
    max_active_runs=3,
    # Runs start at midnight UTC, so this means by 06:00. Counted from when the run was
    # created, not the day it covers, or every catch-up run would count as late.
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=6),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args={
        "owner": "data-platform",
        "retries": 3,
        "retry_delay": timedelta(minutes=1),
        # Wait longer before each new try.
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=10),
        "execution_timeout": timedelta(minutes=5),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["ingest", "frankfurter"],
    doc_md="""
    ### Daily exchange rates

    Collects the European Central Bank's rates for pounds, checks them, and loads them into
    `raw_<env>.frankfurter.rates`. Weekends and holidays have no new rates, so those runs load
    nothing. That is normal.

    Any day can be run again safely: it replaces that day's data. A run started by hand without
    a date collects the last full day.
    """,
)
def ingest_frankfurter() -> None:
    # The imports are inside the tasks because Airflow reads this file often,
    # and slow imports at the top would slow that down.

    # The pool lets only one task call the service at a time.
    @task(pool="frankfurter_api")
    def extract(
        data_interval_start: datetime | None = None,
        data_interval_end: datetime | None = None,
        dag_run: Any = None,
    ) -> list[str]:
        from acme_ingestion import jobs
        from acme_ingestion.core.windows import Window, last_full_day

        if data_interval_start and data_interval_end:
            window = Window(data_interval_start, data_interval_end)
        else:
            # Runs started by hand have no period. This time is fixed when the run is
            # created, so trying again later still collects the same day.
            window = last_full_day(dag_run.run_after)
        return jobs.extract("frankfurter", "rates", [window])

    @task(pool="warehouse_load")
    def load(manifests: list[str]) -> int:
        from acme_ingestion import jobs

        return jobs.load(manifests, warehouse_token())

    @task(outlets=[RATES])
    def validate(manifests: list[str]) -> None:
        from acme_ingestion import jobs

        jobs.validate(manifests, warehouse_token())

    manifests = extract()
    load(manifests) >> validate(manifests)


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


ingest_frankfurter()
