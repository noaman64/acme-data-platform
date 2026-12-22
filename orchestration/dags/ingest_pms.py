"""Copies what changed at the front desk into the warehouse, every hour."""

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

DEFAULTS: dict[str, Any] = {
    "owner": "data-platform",
    "retries": 3,
    "retry_delay": timedelta(minutes=1),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=10),
    "execution_timeout": timedelta(minutes=10),
    "on_failure_callback": alerts.task_failed,
}


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


def front_desk_login() -> dict[str, Any]:
    saved = Connection.get("acme_pms_db")
    return {
        "host": saved.host,
        "port": saved.port,
        "dbname": saved.schema,
        "user": saved.login,
        "password": saved.password,
    }


@task(pool="warehouse_load")
def load(manifests: list[str]) -> int:
    from acme_ingestion import jobs

    return jobs.load(manifests, warehouse_token())


@dag(
    schedule=CronDataIntervalTimetable("0 * * * *", timezone="UTC"),
    # Older data was loaded with "make copy-pms".
    start_date=datetime(2026, 12, 22, tzinfo=UTC),
    # Every hour must be read, or its changes would be missed.
    catchup=True,
    max_active_runs=3,
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=1),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args=DEFAULTS,
    tags=["ingest", "pms"],
    doc_md="""
    ### Hourly front desk changes

    Copies the guests, stays, rooms and bills that changed in the hour, plus the 15 minutes
    before it, into `raw_<env>.pms`. All the tables are read as they were at one moment, so
    they agree with each other.

    Any hour can be run again safely: it replaces that hour's data.
    """,
)
def ingest_pms() -> None:
    @task(pool="pms_database")
    def extract(
        data_interval_start: datetime | None = None,
        data_interval_end: datetime | None = None,
        dag_run: Any = None,
    ) -> list[str]:
        from acme_ingestion import jobs
        from acme_ingestion.core.windows import Window, last_full_hour

        if data_interval_start and data_interval_end:
            window = Window(data_interval_start, data_interval_end)
        else:  # started by hand
            window = last_full_hour(dag_run.run_after)
        return jobs.extract_pms([window], front_desk_login())

    @task(outlets=[Asset("raw.pms")])
    def validate(manifests: list[str]) -> None:
        from acme_ingestion import jobs

        jobs.validate(manifests, warehouse_token())

    manifests = extract()
    load(manifests) >> validate(manifests)


@dag(
    schedule=CronDataIntervalTimetable("0 4 * * 1", timezone="UTC"),
    start_date=datetime(2026, 12, 14, 4, tzinfo=UTC),
    # The list shows what exists now, so making lists for past weeks would be pointless.
    catchup=False,
    max_active_runs=1,
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=6),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args=DEFAULTS,
    tags=["ingest", "pms"],
    doc_md="""
    ### Weekly search for deleted rows

    The hourly copy asks what has changed, and a deleted row can't answer. So once a week this
    lists every ID that still exists, and counts the rows we hold that are not on the list.
    """,
)
def reconcile_pms() -> None:
    @task(pool="pms_database")
    def list_ids(
        data_interval_start: datetime | None = None,
        data_interval_end: datetime | None = None,
        dag_run: Any = None,
    ) -> list[str]:
        from acme_ingestion import jobs
        from acme_ingestion.core.windows import Window, last_full_hour

        if data_interval_start and data_interval_end:
            window = Window(data_interval_start, data_interval_end)
        else:  # started by hand
            window = last_full_hour(dag_run.run_after)
        return jobs.extract_pms_keys(window, front_desk_login())

    @task(pool="warehouse_load")
    def find_deleted(manifests: list[str]) -> dict[str, int]:
        from acme_ingestion import jobs

        return jobs.find_deleted_pms_rows(manifests, warehouse_token())

    manifests = list_ids()
    load(manifests) >> find_deleted(manifests)


ingest_pms()
reconcile_pms()
