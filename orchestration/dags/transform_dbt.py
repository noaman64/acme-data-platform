"""Builds and tests the dbt tables whenever new raw data arrives."""

import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from acme_ingestion import alerts
from airflow.sdk import Asset, DeadlineAlert, DeadlineReference, SyncCallback, dag
from cosmos import DbtTaskGroup, ExecutionConfig, ProfileConfig, ProjectConfig, RenderConfig
from cosmos.constants import InvocationMode, LoadMode, TestBehavior
from cosmos.operators.local import DbtSourceLocalOperator

PROJECT = Path("/opt/airflow/transform")
DBT = "/opt/airflow/dbt_venv/bin/dbt"


def save_results(project_dir: str, context: Any, **_: Any) -> None:
    """Keep dbt's own record of each step in S3."""
    from acme_ingestion import jobs

    task = context["ti"]
    jobs.save_dbt_results(Path(project_dir) / "target", f"{task.run_id}/{task.task_id}")


# Filled in from AWS when each step runs. Airflow hides them in logs and on the website.
# Snowflake's account and user come from the settings in orchestration/envs/.
if os.environ.get("ACME_WAREHOUSE") == "snowflake":
    PROFILES = PROJECT / "snowflake" / "profiles.yml"
    LOGIN = {"SNOWFLAKE_PRIVATE_KEY": "{{ conn.acme_snowflake.password }}"}
else:
    PROFILES = PROJECT / "profiles.yml"
    LOGIN = {"MOTHERDUCK_TOKEN": "{{ conn.acme_warehouse.password }}"}

profile = ProfileConfig(
    profile_name="acme",
    target_name=os.environ.get("ACME_ENV", "dev"),
    profiles_yml_filepath=PROFILES,
)
dbt_options: dict[str, Any] = {
    "env": LOGIN,
    "append_env": True,
    "install_deps": False,  # already in the image
    "callback": save_results,
}


@dag(
    # Runs when ingest_epos has loaded the till files, not at a set time. They are the last
    # daily data to arrive, at 06:15 UTC. Waiting for the exchange rates as well would go
    # wrong: Airflow remembers an update until it is used, so after one extra load of till
    # files, every run would start at midnight with the day before's files.
    schedule=[Asset("raw.epos")],
    catchup=False,
    max_active_runs=1,
    # Each step starts its own copy of dbt, which needs about 200 MB of memory.
    max_active_tasks=4,
    # The till files are loaded soon after 06:15 UTC, so the tables are ready by 08:00.
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=1),
        callback=SyncCallback(alerts.run_late),
    ),
    default_args={
        "owner": "data-platform",
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=15),
        "on_failure_callback": alerts.task_failed,
    },
    tags=["transform", "dbt"],
    doc_md="""
    ### Build the dbt tables

    Each dbt model is its own step, which builds the table and then runs its tests. If a test
    fails, the tables that depend on it are not rebuilt and keep their last good version.

    The last step checks that raw data is still arriving.
    """,
)
def transform_dbt() -> None:
    build = DbtTaskGroup(
        group_id="build",
        project_config=ProjectConfig(
            manifest_path=PROJECT / "target" / "manifest.json", project_name="acme"
        ),
        profile_config=profile,
        execution_config=ExecutionConfig(
            dbt_project_path=PROJECT,
            dbt_executable_path=DBT,
            invocation_mode=InvocationMode.SUBPROCESS,
        ),
        render_config=RenderConfig(
            load_method=LoadMode.DBT_MANIFEST,
            test_behavior=TestBehavior.BUILD,
            emit_datasets=False,
        ),
        operator_args=dbt_options,
    )
    freshness = DbtSourceLocalOperator(
        task_id="check_freshness",
        project_dir=str(PROJECT),
        profile_config=profile,
        dbt_executable_path=DBT,
        invocation_mode=InvocationMode.SUBPROCESS,
        **dbt_options,
    )
    build >> freshness


transform_dbt()
