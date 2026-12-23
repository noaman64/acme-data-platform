"""Copies data from the three outside companies, one pipeline each, every day."""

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

# The company, and whether it can say what changed on a past day.
COMPANIES = (("procurement", True), ("workforce", True), ("loyalty", False))


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


def make_pipeline(source: str, can_read_the_past: bool) -> None:
    @dag(
        dag_id=f"ingest_{source}",
        # Whole days, so they join up exactly with the past that "make copy-company" loads.
        schedule=CronDataIntervalTimetable("0 0 * * *", timezone="UTC"),
        start_date=datetime(2026, 12, 22, tzinfo=UTC),
        # A company that can only send everything needs reading once, not once for each day.
        catchup=can_read_the_past,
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
        tags=["ingest", source],
        doc_md=f"""
        ### Daily {source} data

        Reads the company's web service page by page and copies its records into
        `raw_<env>.{source}`. Any day can be run again safely: it replaces that day's data.

        How to sign in, how to page and what to read are settings in
        `acme_ingestion/sources/companies.py`.
        """,
    )
    def ingest() -> None:
        @task(pool="company_apis")
        def extract(
            data_interval_start: datetime | None = None,
            data_interval_end: datetime | None = None,
            dag_run: Any = None,
        ) -> list[str]:
            from acme_ingestion import jobs
            from acme_ingestion.core.windows import Window, last_full_day

            if data_interval_start and data_interval_end:
                window = Window(data_interval_start, data_interval_end)
            else:  # started by hand
                window = last_full_day(dag_run.run_after)
            saved = Connection.get(f"acme_{source}_api")
            return jobs.extract_company(
                source, [window], str(saved.host), saved.login or "", str(saved.password)
            )

        @task(pool="warehouse_load")
        def load(manifests: list[str]) -> int:
            from acme_ingestion import jobs

            return jobs.load(manifests, warehouse_token())

        @task(outlets=[Asset(f"raw.{source}")])
        def validate(manifests: list[str]) -> None:
            from acme_ingestion import jobs

            jobs.validate(manifests, warehouse_token())
            jobs.keep_newest_copies(manifests, warehouse_token())

        manifests = extract()
        load(manifests) >> validate(manifests)

    ingest()


for company in COMPANIES:
    make_pipeline(*company)
