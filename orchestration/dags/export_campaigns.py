"""Saves the list of guests for a marketing campaign, every week."""

from datetime import UTC, datetime, timedelta
from typing import Any

from acme_ingestion import alerts
from airflow.sdk import Connection, DeadlineAlert, DeadlineReference, SyncCallback, dag, task


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


@dag(
    # Mondays at 08:00, after the dbt tables are ready.
    schedule="0 8 * * 1",
    start_date=datetime(2026, 12, 21, tzinfo=UTC),
    # An old list is no use, because consent may have changed since.
    catchup=False,
    max_active_runs=1,
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=1),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args={
        "owner": "data-platform",
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=10),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["export", "guests"],
    doc_md="""
    ### Weekly campaign list

    Guests who agreed to marketing, last stayed over a year ago and have nothing booked. Saved
    to S3 as a CSV file with a summary beside it, for a marketing system to pick up. Outside
    prod, names and emails are hidden, so nobody can be contacted by mistake.
    """,
)
def export_campaigns() -> None:
    @task(pool="warehouse_load")
    def export_lapsed_guests(dag_run: Any = None) -> int:
        from acme_ingestion import exports, jobs

        day = dag_run.run_after.date()
        return jobs.export(exports.LAPSED_GUESTS, day, warehouse_token())

    export_lapsed_guests()


export_campaigns()
