from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from acme_reference import Reference, load_reference
from acme_simulator import history, settings
from acme_simulator.changes import FinalRows

UNTIL = datetime(2025, 3, 1, 12, tzinfo=UTC)


REAL = load_reference()
TWO_HOTELS = Reference(hotels=REAL.hotels[1:3], suppliers=REAL.suppliers)


@pytest.fixture(scope="session")
def small_world() -> Iterator[pytest.MonkeyPatch]:
    """Two hotels and short booking times, so tests are quick."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "MAX_LEAD_DAYS", 40)
        patch.setattr(history, "load_reference", lambda: TWO_HOTELS)
        yield patch


@pytest.fixture(scope="session")
def final(small_world: pytest.MonkeyPatch) -> FinalRows:
    return history.final_rows(UNTIL)
