"""Ways to read a long list from a web service, one page at a time.

Each takes a function that asks for one page, and gives every record in turn.
"""

import logging
from collections.abc import Callable, Iterator, Mapping
from typing import Any

log = logging.getLogger(__name__)

Record = dict[str, Any]
Ask = Callable[[Mapping[str, str]], Any]


class ListKeepsChangingError(Exception):
    """The list changed every time we read it, so we can't be sure we have it all."""


def by_last_id(ask: Ask, *, key: str, parameter: str, size: int) -> Iterator[Record]:
    """Ask for what comes after the last ID we have. A changing list can't make us skip one."""
    last = "0"
    while True:
        page = ask({parameter: last, "limit": str(size)})
        yield from page
        if len(page) < size:
            return
        following = str(page[-1][key])
        if following == last:
            raise ValueError(f"The service sent the same page twice, after {last}")
        last = following


def by_cursor(ask: Ask, *, records: str, cursor: str) -> Iterator[Record]:
    """Each page says where the next one starts."""
    place: str | None = None
    while True:
        page = ask({"cursor": place} if place else {})
        yield from page[records]
        if not page[cursor]:
            return
        if page[cursor] == place:
            raise ValueError("The service sent the same page twice")
        place = page[cursor]


def by_page_number(ask: Ask, *, key: str, size: int, attempts: int = 3) -> Iterator[Record]:
    """Read numbered pages, and start again if the list changed underneath us.

    When a record is deleted, all the later ones move up a place, so one can slip between
    two pages. The total gives that away.
    """
    for attempt in range(1, attempts + 1):
        found: dict[Any, Record] = {}
        number, total, shrank = 1, 0, False
        while True:
            page = ask({"page": str(number), "page_size": str(size)})
            shrank = shrank or page["total"] < total
            total = page["total"]
            found.update((record[key], record) for record in page["results"])
            if len(page["results"]) < size:
                break
            number += 1
        # New records go at the end, so growing is harmless as long as nothing is missing.
        if not shrank and len(found) >= total:
            yield from found.values()
            return
        log.warning("list changed while reading", extra={"attempt": attempt})
    raise ListKeepsChangingError(f"The list changed during all {attempts} attempts")
