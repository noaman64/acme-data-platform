import runpy
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from acme_reference import Reference, load_bank_holidays, load_reference
from pydantic import ValidationError


@pytest.fixture
def data() -> dict[str, Any]:
    """The real file's contents, for tests to break."""
    return load_reference().model_dump()


def test_file_is_valid() -> None:
    reference = load_reference()
    assert len(reference.hotels) == 6
    assert {supplier.currency for supplier in reference.suppliers} == {"GBP", "EUR"}


def test_every_hotel_can_serve_guests() -> None:
    for hotel in load_reference().hotels:
        assert hotel.total_rooms > 0
        assert {outlet.kind for outlet in hotel.outlets} == {"restaurant", "bar"}
        assert all(outlet.code.startswith(f"{hotel.code}-") for outlet in hotel.outlets)


def test_repeated_codes_are_refused(data: dict[str, Any]) -> None:
    data["hotels"][1]["code"] = data["hotels"][0]["code"]
    with pytest.raises(ValidationError, match="more than once"):
        Reference.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("latitude", -3.1883),  # latitude and longitude swapped
        ("rooms", {"penthouse": 3}),
        ("rooms", {"standard": 0}),
        ("adress", "a misspelled field"),
    ],
)
def test_mistakes_in_a_hotel_are_refused(data: dict[str, Any], field: str, value: Any) -> None:
    data["hotels"][0][field] = value
    with pytest.raises(ValidationError):
        Reference.model_validate(data)


def test_currency_we_cannot_convert_is_refused(data: dict[str, Any]) -> None:
    data["suppliers"][0]["currency"] = "JPY"
    with pytest.raises(ValidationError):
        Reference.model_validate(data)


def test_scotland_has_its_own_bank_holidays() -> None:
    st_andrews_day, christmas = date(2026, 11, 30), date(2026, 12, 25)
    assert {st_andrews_day, christmas} <= load_bank_holidays("Scotland")
    assert christmas in load_bank_holidays("Wales")
    assert st_andrews_day not in load_bank_holidays("Wales")


def test_the_dbt_seeds_match() -> None:
    """If this fails, run: uv run python scripts/make_dbt_seeds.py"""
    top = Path(__file__).parents[3]
    make_seeds = runpy.run_path(str(top / "scripts" / "make_dbt_seeds.py"))["make_seeds"]
    for name, body in make_seeds().items():
        assert (top / "transform" / "seeds" / name).read_text(encoding="utf-8") == body, name
