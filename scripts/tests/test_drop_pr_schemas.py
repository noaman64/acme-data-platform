"""This script deletes tables, so check that it only finds the right ones."""

import importlib.util
from pathlib import Path

import duckdb

SCRIPT = Path(__file__).parents[1] / "drop_pr_schemas.py"


def test_only_finds_one_pull_requests_schemas() -> None:
    spec = importlib.util.spec_from_file_location("drop_pr_schemas", SCRIPT)
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    with duckdb.connect() as connection:
        for name in ("pr_1", "pr_1_marts", "pr_12_marts", "marts", "main_marts", "pr_1x"):
            connection.execute(f"CREATE SCHEMA {name}")
        assert script.find_schemas(connection, "memory", 1) == ["pr_1", "pr_1_marts"]
        assert script.find_schemas(connection, "memory", 2) == []
