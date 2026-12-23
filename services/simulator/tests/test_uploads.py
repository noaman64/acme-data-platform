from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

import psycopg
import pytest
from acme_simulator import uploads
from acme_simulator.tills import TillFile, Tills
from acme_simulator.uploads import Uploads

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)


class FakeDatabase:
    """Remembers places the way the progress table does."""

    def __init__(self) -> None:
        self.places: dict[str, datetime] = {}

    def execute(self, command: str, values: Any = None) -> "FakeDatabase":
        if command.startswith("INSERT"):
            self.places[values[0]] = values[1]
        return self

    def fetchall(self) -> list[Any]:
        return list(self.places.items())


class FakeTills:
    """One file every hour."""

    def files(self, start: datetime, end: datetime) -> list[TillFile]:
        count = int((end - start) / timedelta(hours=1))
        return [TillFile(start, "EDI", f"{number}.csv", b"") for number in range(count)]


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    monkeypatch.setattr(uploads, "upload", lambda env, files: found.append((env, len(files))))
    return found


def open_uploads(database: FakeDatabase) -> Uploads:
    return Uploads(cast("psycopg.Connection[Any]", database))


def test_nothing_is_sent_until_an_environment_is_switched_on(sent: list[Any]) -> None:
    found = open_uploads(FakeDatabase())
    assert found.send(cast(Tills, FakeTills()), NOW) == 0
    assert sent == []
    assert found.oldest_day_needed() == date.max


def test_carries_on_from_its_place_after_a_restart(sent: list[Any]) -> None:
    database = FakeDatabase()
    first = open_uploads(database)
    first.switch_on("dev", NOW - timedelta(hours=5))
    first.send(cast(Tills, FakeTills()), NOW)
    second = open_uploads(database)
    second.switch_on("dev", NOW - timedelta(days=700))  # already on, so this changes nothing
    second.send(cast(Tills, FakeTills()), NOW + timedelta(hours=2))
    assert sent == [("dev", 5), ("dev", 2)]


def test_a_failed_upload_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(env: str, files: list[TillFile]) -> None:
        raise OSError("network")

    database = FakeDatabase()
    found = open_uploads(database)
    found.switch_on("dev", NOW - timedelta(hours=5))
    monkeypatch.setattr(uploads, "upload", fail)
    with pytest.raises(OSError):
        found.send(cast(Tills, FakeTills()), NOW)
    assert database.places == {}
    assert found.places == {"dev": NOW - timedelta(hours=5)}
