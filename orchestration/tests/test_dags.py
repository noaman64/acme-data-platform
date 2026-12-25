"""Checks every pipeline file. Run inside the Airflow image with "make test-dags"."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from acme_ingestion import alerts
from airflow.dag_processing.dagbag import DagBag
from airflow.timetables.interval import CronDataIntervalTimetable

FOLDER = "/opt/airflow/dags"


@pytest.fixture(scope="module")
def dags() -> DagBag:
    return DagBag(FOLDER)


def test_every_file_loads(dags: DagBag) -> None:
    assert dags.import_errors == {}
    assert dags.dags


def test_every_pipeline_follows_the_rules(dags: DagBag) -> None:
    for name, dag in dags.dags.items():
        assert dag.tags, f"{name} has no tags"
        assert dag.doc_md, f"{name} has no description"
        assert dag.deadline, f"{name} could be late without anyone knowing"
        for task in dag.tasks:
            assert task.owner == "data-platform", f"{task.task_id} in {name} has no owner"
            assert task.retries >= 1, f"{task.task_id} in {name} never tries again"
            assert task.execution_timeout, f"{task.task_id} in {name} could run forever"
            assert task.on_failure_callback, f"{task.task_id} in {name} fails silently"


def test_files_load_quickly() -> None:
    """Airflow reads these files often, so slow imports belong inside tasks."""
    start = time.monotonic()
    DagBag(FOLDER)
    assert time.monotonic() - start < 5


def test_rates_run_covers_one_whole_day(dags: DagBag) -> None:
    dag = dags.dags["ingest_frankfurter"]
    assert isinstance(dag.timetable, CronDataIntervalTimetable)
    interval = dag.timetable.infer_manual_data_interval(
        run_after=datetime(2026, 12, 23, 9, tzinfo=UTC)
    )
    assert interval.start == datetime(2026, 12, 22, tzinfo=UTC)
    assert interval.end == datetime(2026, 12, 23, tzinfo=UTC)


def test_rates_steps_run_in_order(dags: DagBag) -> None:
    dag = dags.dags["ingest_frankfurter"]
    assert dag.get_task("load").upstream_task_ids == {"extract"}
    assert "load" in dag.get_task("validate").upstream_task_ids


def test_every_dbt_model_has_its_own_step(dags: DagBag) -> None:
    dag = dags.dags["transform_dbt"]
    staging = next(t for t in dag.task_ids if "stg_frankfurter__rates" in t)
    final = next(t for t in dag.task_ids if "fct_exchange_rates" in t)
    assert staging in dag.get_task(final).upstream_task_ids
    snapshot = next(t for t in dag.task_ids if "snp_pms__guests" in t)
    assert any("stg_pms__guests" in t for t in dag.get_task(snapshot).upstream_task_ids)
    # Comparing tables waits for everything that nothing else waits for.
    last = {t.task_id for t in dag.tasks if t.downstream_task_ids == {"compare_tables"}}
    assert final in last
    assert last == dag.get_task("compare_tables").upstream_task_ids
    assert dag.get_task("check_freshness").upstream_task_ids == {"compare_tables"}
    guests = next(t for t in dag.task_ids if "dim_guests" in t)
    assert snapshot in dag.get_task(guests).upstream_task_ids


def test_tables_are_only_compared_once_all_are_built(dags: DagBag) -> None:
    """Comparing a new table with one that is still yesterday's fails for no good reason."""
    dag = dags.dags["transform_dbt"]
    compared = set(dag.get_task("compare_tables").select)
    assert "pnl_adds_up_to_the_facts" in compared
    assert any(name.startswith("relationships_") for name in compared)
    assert not any(name.startswith(("unique_", "not_null_")) for name in compared)
    steps = [t for t in dag.tasks if t.task_id.startswith("build.")]
    assert steps
    for step in steps:
        assert step.env["DBT_INDIRECT_SELECTION"] == "cautious", step.task_id


def test_dbt_steps_never_share_a_saved_project(dags: DagBag) -> None:
    """The saved copy points at the temporary folder of whichever step wrote it."""
    for step in dags.dags["transform_dbt"].tasks:
        assert not step.partial_parse, step.task_id


def test_transform_starts_when_till_sales_arrive(dags: DagBag) -> None:
    """They are the last daily data to arrive."""
    updated = {asset.name for asset in dags.dags["ingest_epos"].get_task("load").outlets}
    condition = dags.dags["transform_dbt"].timetable.asset_condition
    assert {asset.name for asset in condition.objects} == updated


def test_an_old_campaign_list_is_never_sent(dags: DagBag) -> None:
    """Someone may have withdrawn their consent since, so missed weeks are not caught up."""
    assert not dags.dags["export_campaigns"].catchup


def test_front_desk_run_covers_one_hour(dags: DagBag) -> None:
    dag = dags.dags["ingest_pms"]
    interval = dag.timetable.infer_manual_data_interval(
        run_after=datetime(2026, 12, 23, 9, 20, tzinfo=UTC)
    )
    assert interval.start == datetime(2026, 12, 23, 8, tzinfo=UTC)
    assert interval.end == datetime(2026, 12, 23, 9, tzinfo=UTC)
    assert dag.catchup, "a missed hour would never be read"
    assert dag.get_task("load").upstream_task_ids == {"extract"}
    assert "load" in dag.get_task("validate").upstream_task_ids


def test_booking_place_is_saved_last(dags: DagBag) -> None:
    """Saving it any earlier could skip changes that never reached the warehouse."""
    dag = dags.dags["ingest_booking_cdc"]
    assert "extract" in dag.get_task("load").upstream_task_ids
    assert "load" in dag.get_task("validate").upstream_task_ids
    assert "validate" in dag.get_task("save_place").upstream_task_ids
    assert dag.get_task("save_place").downstream_task_ids == set()
    assert dag.max_active_runs == 1


def test_till_files_are_loaded_one_run_at_a_time(dags: DagBag) -> None:
    dag = dags.dags["ingest_epos"]
    assert dag.get_task("load").upstream_task_ids == {"find_new_files"}
    assert dag.max_active_runs == 1


def test_till_files_wait_for_every_hotel_but_not_for_ever(dags: DagBag) -> None:
    dag = dags.dags["ingest_epos"]
    wait = dag.get_task("wait_for_every_hotel")
    assert dag.get_task("find_new_files").upstream_task_ids == {wait.task_id}
    # Gives its worker back between looks, and leaves time to build the tables by 08:00.
    assert wait.mode == "reschedule"
    assert wait.timeout <= 60 * 60
    # One hotel's broken till must not hold up the others.
    assert dag.get_task("find_new_files").trigger_rule == "all_done"


def test_every_company_has_its_own_pipeline(dags: DagBag) -> None:
    for name in ("procurement", "workforce", "loyalty"):
        dag = dags.dags[f"ingest_{name}"]
        assert dag.get_task("load").upstream_task_ids == {"extract"}
        # Loyalty can only send everything, so past days would all be the same copy.
        assert dag.catchup == (name != "loyalty")
        interval = dag.timetable.infer_manual_data_interval(
            run_after=datetime(2026, 12, 24, 9, tzinfo=UTC)
        )
        assert interval.start == datetime(2026, 12, 23, tzinfo=UTC)
        assert interval.end == datetime(2026, 12, 24, tzinfo=UTC)


def test_weather_has_one_step_per_hotel(dags: DagBag) -> None:
    dag = dags.dags["ingest_open_meteo"]
    assert dag.get_task("extract").is_mapped
    assert dag.get_task("load").upstream_task_ids == {"extract"}


def test_every_alert_comes_from_the_shared_code(dags: DagBag) -> None:
    """That code adds the severity, the owner and the link to a runbook."""
    for name, dag in dags.dags.items():
        for deadline in dag.deadline if isinstance(dag.deadline, list) else [dag.deadline]:
            assert deadline.callback.path == "acme_ingestion.alerts.run_late", name
        for task in dag.tasks:
            callbacks = task.on_failure_callback
            callbacks = callbacks if isinstance(callbacks, list | tuple) else [callbacks]
            assert list(callbacks) == [alerts.task_failed], f"{task.task_id} in {name}"
            assert task.owner == alerts.OWNER


def test_every_final_table_has_a_freshness_target() -> None:
    from acme_ingestion.freshness import read_targets

    manifest = Path("/opt/airflow/transform/target/manifest.json")
    nodes = json.loads(manifest.read_text())["nodes"].values()
    final = {
        node["name"]
        for node in nodes
        if node["resource_type"] == "model" and node["path"].startswith("marts/")
    }
    assert final
    assert set(read_targets(manifest)) == final


def test_targets_are_checked_after_they_are_due(dags: DagBag) -> None:
    from acme_ingestion.freshness import read_targets

    latest = max(read_targets(Path("/opt/airflow/transform/target/manifest.json")).values())
    minute, hour, *_ = dags.dags["check_freshness_targets"].schedule.split()
    assert (int(hour), int(minute)) > (latest.hour, latest.minute)


def test_late_tables_are_reported_even_if_saving_fails(dags: DagBag) -> None:
    dag = dags.dags["check_freshness_targets"]
    assert dag.get_task("report").upstream_task_ids == {"check"}
    assert dag.get_task("save").upstream_task_ids == {"check"}


def test_clean_up_only_deletes_old_airflow_records(dags: DagBag) -> None:
    dag = dags.dags["clean_up"]
    assert set(dag.task_ids) == {"delete_old_airflow_records", "check_old_files"}
    command = dag.get_task("delete_old_airflow_records").bash_command
    assert command.count("airflow db") == 1
    assert "airflow db clean" in command
    assert "90 days ago" in command
    # Nothing here may reach the warehouse, where raw data and snapshots are.
    source = Path(dag.fileloc).read_text()
    assert "Connection" not in source
    assert "MOTHERDUCK" not in source.upper()


def test_dbt_uses_the_warehouse_that_airflow_is_set_to(monkeypatch: pytest.MonkeyPatch) -> None:
    file = "/opt/airflow/dags/transform_dbt.py"
    found = {}
    for warehouse in ("motherduck", "snowflake"):
        monkeypatch.setenv("ACME_WAREHOUSE", warehouse)
        bag = DagBag(file)
        assert bag.import_errors == {}
        step = bag.dags["transform_dbt"].get_task("check_freshness")
        found[warehouse] = (step.profile_config.profiles_yml_filepath.parent.name, set(step.env))
    assert found == {
        "motherduck": ("transform", {"MOTHERDUCK_TOKEN", "DBT_INDIRECT_SELECTION"}),
        "snowflake": ("snowflake", {"SNOWFLAKE_PRIVATE_KEY", "DBT_INDIRECT_SELECTION"}),
    }
