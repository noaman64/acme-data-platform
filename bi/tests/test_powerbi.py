"""Checks the Power BI report against the tables it reads, without needing Power BI."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[2]
REPORT = ROOT / "bi/powerbi/Hotel performance.Report"
MODEL = ROOT / "bi/powerbi/Hotel performance.SemanticModel/definition"


def dbt_tables() -> dict[str, dict[str, Any]]:
    """Each final table's columns, as its contract describes them."""
    tables = {}
    for file in (ROOT / "transform/models/marts").rglob("*.yml"):
        for model in yaml.safe_load(file.read_text()).get("models", []):
            tables[model["name"]] = {column["name"]: column for column in model["columns"]}
    return tables


def report_tables() -> dict[str, str]:
    return {file.stem: file.read_text() for file in (MODEL / "tables").glob("*.tmdl")}


def fields(part: Any) -> Iterator[tuple[str, str, str]]:
    """Every column and measure that a page uses: its kind, table and name."""
    if isinstance(part, dict):
        for kind in ("Column", "Measure"):
            if kind in part:
                table = part[kind]["Expression"]["SourceRef"]["Entity"]
                yield kind.lower(), table, part[kind]["Property"]
        for value in part.values():
            yield from fields(value)
    elif isinstance(part, list):
        for value in part:
            yield from fields(value)


def test_report_only_reads_columns_that_exist() -> None:
    known = dbt_tables()
    for name, text in report_tables().items():
        source = re.search(r'Item = "(\w+)"', text)
        assert source, f"{name} has no source table"
        used = set(re.findall(r"sourceColumn: (\w+)", text))
        assert used, f"{name} has no columns"
        assert used <= known[source[1]].keys(), f"{name} reads columns that are gone"


def test_report_has_no_personal_details() -> None:
    known = dbt_tables()
    for text in report_tables().values():
        source = re.search(r'Item = "(\w+)"', text)
        assert source
        for name in re.findall(r"sourceColumn: (\w+)", text):
            meta = known[source[1]][name].get("config", {}).get("meta", {})
            assert not meta.get("contains_pii"), f"{name} is a personal detail"


def test_every_chart_uses_fields_that_exist() -> None:
    tables = report_tables()
    charts = list(REPORT.rglob("visual.json"))
    assert charts
    for chart in charts:
        used = list(fields(json.loads(chart.read_text())))
        assert used, f"{chart.parent.name} shows nothing"
        for kind, table, name in used:
            written = f"'{name}'" if " " in name else name
            pattern = rf"^\t{kind} {re.escape(written)}( =|$)"
            assert re.search(pattern, tables[table], re.MULTILINE), f"{chart}: {name}"


def test_no_password_or_token_is_saved() -> None:
    for file in (ROOT / "bi/powerbi").rglob("*"):
        if file.is_file():
            assert not re.search(r"eyJ[\w-]{10}|password", file.read_text(), re.IGNORECASE)
