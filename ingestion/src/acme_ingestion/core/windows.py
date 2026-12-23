"""How data is split into batches.

Time windows include their start but not their end, so they never overlap.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")


class Batch(Protocol):
    """Anything that can name a batch and say which times it covers."""

    @property
    def start(self) -> datetime: ...
    @property
    def end(self) -> datetime: ...
    @property
    def label(self) -> str: ...


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        for value in (self.start, self.end):
            if value.utcoffset() != timedelta(0):
                raise ValueError(f"Window times must be in UTC: {value}")
        if self.start >= self.end:
            raise ValueError(f"Window must start before it ends: {self.start} to {self.end}")

    @property
    def label(self) -> str:
        """Used in folder names, for example 20261001T000000Z__20261002T000000Z."""
        pattern = "%Y%m%dT%H%M%SZ"
        return f"{self.start.strftime(pattern)}__{self.end.strftime(pattern)}"


@dataclass(frozen=True)
class LogSlice:
    """Part of a stream of changes, named after its first change instead of a time range."""

    start: datetime
    end: datetime
    first_offset: int

    @property
    def label(self) -> str:
        """For example 20261223T114822Z__000000160288. The time tells apart two streams
        that both start from 0, such as before and after a new full copy."""
        return f"{self.start:%Y%m%dT%H%M%SZ}__{self.first_offset:012d}"


@dataclass(frozen=True)
class TillDay:
    """One hotel's trading day, from 4am to 4am in the UK."""

    hotel: str
    day: date

    @property
    def start(self) -> datetime:
        return datetime.combine(self.day, time(4), tzinfo=UK).astimezone(UTC)

    @property
    def end(self) -> datetime:
        return TillDay(self.hotel, self.day + timedelta(days=1)).start

    @property
    def label(self) -> str:
        return f"{self.hotel}_{self.day:%Y%m%d}"


def daily_windows(start: date, end: date) -> Iterator[Window]:
    """One window per day, from start up to but not including end."""
    if start >= end:
        raise ValueError(f"Start must be before end: {start} to {end}")
    day = datetime.combine(start, time(), tzinfo=UTC)
    last = datetime.combine(end, time(), tzinfo=UTC)
    while day < last:
        yield Window(day, day + timedelta(days=1))
        day += timedelta(days=1)


def monthly_windows(start: date, end: date) -> Iterator[Window]:
    """One window per calendar month, for loading years of history quickly."""
    if start >= end:
        raise ValueError(f"Start must be before end: {start} to {end}")
    while start < end:
        next_month = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        stop = min(next_month, end)
        yield Window(
            datetime.combine(start, time(), tzinfo=UTC), datetime.combine(stop, time(), tzinfo=UTC)
        )
        start = stop


def last_full_hour(moment: datetime) -> Window:
    """The last whole hour that had ended by this moment."""
    end = moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return Window(end - timedelta(hours=1), end)


def last_full_day(moment: datetime) -> Window:
    """The last whole UTC day that had ended by this moment."""
    end = moment.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return Window(end - timedelta(days=1), end)
