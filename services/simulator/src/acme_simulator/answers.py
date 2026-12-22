"""Records which rows in the other systems are really the same person."""

from collections.abc import Iterator
from typing import Any

from acme_simulator.changes import Change
from acme_simulator.people import Person


class Answers:
    def __init__(self) -> None:
        self._known: set[int] = set()

    def add(self, person: Person, system: str, source_id: Any) -> Iterator[Change]:
        if person.number not in self._known:
            self._known.add(person.number)
            names = {"first_name": person.first_name, "last_name": person.last_name}
            key = person.person_id
            yield Change("truth", "people", "insert", (key,), {"person_id": key, **names})
        record = {"source_system": system, "source_id": str(source_id)}
        values = {**record, "person_id": person.person_id}
        yield Change("truth", "person_records", "insert", tuple(record.values()), values)

    def remove(self, system: str, source_id: Any) -> Iterator[Change]:
        yield Change("truth", "person_records", "delete", (system, str(source_id)), {})
