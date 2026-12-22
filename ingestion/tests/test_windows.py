from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from acme_ingestion.core.windows import Window, daily_windows


def test_days_have_no_gaps_or_overlaps() -> None:
    windows = list(daily_windows(date(2026, 2, 27), date(2026, 3, 2)))
    assert len(windows) == 3
    assert all(a.end == b.start for a, b in zip(windows, windows[1:], strict=False))
    assert windows[-1].end == datetime(2026, 3, 2, tzinfo=UTC)


def test_label() -> None:
    window = next(daily_windows(date(2026, 10, 1), date(2026, 10, 2)))
    assert window.label == "20261001T000000Z__20261002T000000Z"


def test_empty_range_is_an_error() -> None:
    with pytest.raises(ValueError, match="before"):
        list(daily_windows(date(2026, 10, 1), date(2026, 10, 1)))


@pytest.mark.parametrize("zone", [None, timezone(timedelta(hours=1))])
def test_times_must_be_utc(zone: timezone | None) -> None:
    with pytest.raises(ValueError, match="UTC"):
        Window(datetime(2026, 10, 1, tzinfo=zone), datetime(2026, 10, 2, tzinfo=zone))
