"""Collects the weather at each hotel, every day."""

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


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


@dag(
    schedule=CronDataIntervalTimetable("0 0 * * *", timezone="UTC"),
    # Older weather was loaded with "make copy-weather".
    start_date=datetime(2026, 12, 22, tzinfo=UTC),
    catchup=True,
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
        "execution_timeout": timedelta(minutes=10),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["ingest", "weather"],
    doc_md="""
    ### Daily weather at each hotel

    One step per hotel, worked out from the shared list of hotels when the run starts, so a new
    hotel needs no change here. Each step reads the last 10 days again, because the newest days
    are corrected later. If one hotel fails, only that one is tried again.

    Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
    """,
)
def ingest_open_meteo() -> None:
    @task
    def list_hotels() -> list[str]:
        from acme_reference import load_reference

        return [hotel.code for hotel in load_reference().hotels]

    @task(pool="open_meteo_api")
    def extract(
        hotel: str, data_interval_start: datetime | None = None, dag_run: Any = None
    ) -> str:
        from acme_ingestion import jobs
        from acme_ingestion.core.windows import last_full_day

        started = data_interval_start or last_full_day(dag_run.run_after).start
        return jobs.extract_weather(hotel, started.date())

    @task(pool="warehouse_load")
    def load(manifests: list[str]) -> int:
        from acme_ingestion import jobs

        return jobs.load(manifests, warehouse_token())

    @task(outlets=[Asset("raw.open_meteo")])
    def validate(manifests: list[str]) -> None:
        from acme_ingestion import jobs

        jobs.validate(manifests, warehouse_token())

    manifests = extract.expand(hotel=list_hotels())
    load(manifests) >> validate(manifests)


ingest_open_meteo()
