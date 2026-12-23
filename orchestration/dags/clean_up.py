"""Deletes Airflow's old records, and checks that S3 deletes old files, every week."""

from datetime import UTC, datetime, timedelta

from acme_ingestion import alerts
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DeadlineAlert, DeadlineReference, SyncCallback, dag, task

# The date is worked out from the clock when the step runs, so a run started with an odd date
# can't delete newer records. Airflow hides its own database from tasks, so the address comes
# from a setting in docker-compose.yaml. If that is missing, the step stops.
DELETE_OLD_RECORDS = """
set -euo pipefail
export AIRFLOW__DATABASE__SQL_ALCHEMY_CONN="${ACME_AIRFLOW_DATABASE:?is not set}"
airflow db clean \
  --clean-before-timestamp "$(date --utc --date '90 days ago' +%Y-%m-%dT%H:%M:%S+00:00)" \
  --skip-archive --batch-size 10000 --error-on-cleanup-failure --yes
"""


@dag(
    # Sundays, when little else is running.
    schedule="0 5 * * 0",
    start_date=datetime(2026, 12, 20, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=6),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args={
        "owner": "data-platform",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=30),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["monitoring", "clean-up"],
    doc_md="""
    ### Weekly clean-up

    - Deletes Airflow's own records of runs that are over 90 days old. The newest scheduled run
      of each pipeline is always kept, so Airflow knows where to carry on from.
    - Checks that S3 is deleting old files, such as dbt's records and campaign lists, and sends
      an alert if it is not. S3 deletes the files itself, using lifecycle rules.

    It never touches the warehouse, and it can't delete anything in S3.
    """,
)
def clean_up() -> None:
    BashOperator(task_id="delete_old_airflow_records", bash_command=DELETE_OLD_RECORDS)

    @task
    def check_old_files() -> None:
        from acme_ingestion import old_files

        if found := old_files.find_old_files():
            alerts.files_kept_too_long(found)

    check_old_files()


clean_up()
