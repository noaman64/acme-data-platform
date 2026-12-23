"""Checks every morning that the final tables were updated on time."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from acme_ingestion import alerts
from airflow.sdk import Connection, DeadlineAlert, DeadlineReference, SyncCallback, dag, task

# dbt's list of tables, made when the image is built. It holds each table's target.
MANIFEST = Path("/opt/airflow/transform/target/manifest.json")


def warehouse_token() -> str:
    token = Connection.get("acme_warehouse").password
    if not token:
        raise ValueError("The acme_warehouse connection has no token")
    return token


@dag(
    # Just after the targets, which are at 08:00 UTC.
    schedule="5 8 * * *",
    start_date=datetime(2026, 12, 23, tzinfo=UTC),
    # An alert about a morning that is long gone helps nobody.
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
    tags=["monitoring"],
    doc_md="""
    ### Were the tables updated on time?

    Compares when dbt last built each final table with that table's target time. Late tables
    are reported in one alert. Every result is saved in `raw_<env>.ops.slo_daily`.

    The times come from the records that dbt leaves in S3, so nothing is rebuilt. Only saving
    the results uses the warehouse. A table built by hand, outside Airflow, is not seen.

    This catches a morning when `transform_dbt` never started, which its own alerts can't.
    """,
)
def check_freshness_targets() -> None:
    @task
    def check(dag_run: Any = None) -> list[dict[str, Any]]:
        from acme_ingestion import freshness

        return freshness.check_targets(MANIFEST, dag_run.run_after.date())

    # Separate from saving, so the alert is sent even when the warehouse can't be used.
    @task
    def report(results: list[dict[str, Any]]) -> None:
        late = {r["table_name"]: r["reason"] for r in results if not r["is_met"]}
        if late:
            alerts.tables_late(late)

    @task(pool="warehouse_load")
    def save(results: list[dict[str, Any]]) -> None:
        from acme_ingestion import freshness

        freshness.save_results(results, warehouse_token())

    results = check()
    report(results)
    save(results)


check_freshness_targets()
