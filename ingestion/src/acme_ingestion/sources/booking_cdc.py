"""The online booking platform, followed through change data capture.

Debezium reads the database's log and writes every insert, update and delete to Redpanda,
in order, one topic per table. This reads the topics from where it last stopped, and saves
the changes to S3. A topic numbers its messages from 0, and that number is the "offset".
"""

import json
import logging
import time
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Any

from confluent_kafka import Consumer, Message, TopicPartition

from acme_ingestion.core.raw_writer import RawWriter, manifest_key
from acme_ingestion.core.windows import LogSlice

log = logging.getLogger(__name__)

SOURCE = "booking_cdc"
TABLES = ["accounts", "bookings", "booking_lines", "payments"]
HEARTBEAT_TOPIC = "__debezium-heartbeat.booking"

# Debezium says it is alive every minute, even when nothing changes.
MAX_SILENCE = timedelta(minutes=10)
# Enough for an hour in one file, while the first full copy still fits in memory.
BATCH_SIZE = 50_000
WAIT_SECONDS = 30.0


class LostChangesError(Exception):
    """Changes we have not read are gone, so the tables need a new full copy."""


def topic(table: str) -> str:
    return f"booking.public.{table}"


def open_consumer(servers: str, env: str) -> Consumer:
    return Consumer(
        {
            "bootstrap.servers": servers,
            # Each environment has its own name, so each keeps its own place.
            "group.id": f"acme-{env}",
            # The place is only saved by save_place, once the changes are safely loaded.
            "enable.auto.commit": False,
            # A place that no longer exists is an error, never a reason to skip ahead.
            "auto.offset.reset": "error",
        }
    )


def extract_changes(
    consumer: Consumer, writer: RawWriter, run_id: str
) -> tuple[list[str], dict[str, int]]:
    """Save every change not read yet.

    Returns where each manifest is, and the place to start from next time in each table.
    """
    check_heartbeat(consumer)
    manifests = []
    places = {}
    for table in TABLES:
        start, stop = find_unread(consumer, topic(table))
        for messages in batched(read(consumer, topic(table), start, stop), BATCH_SIZE):
            records = [to_record(message) for message in messages]
            times = [datetime.fromisoformat(record["committed_at"]) for record in records]
            # Named after its first change, so reading from the same place again replaces it.
            part = LogSlice(times[0], max(times), records[0]["offset"])
            writer.write(SOURCE, table, part, run_id, records, inside="after")
            manifests.append(manifest_key(SOURCE, table, part))
        places[table] = stop
        log.info("changes read", extra={"entity": table, "run_id": run_id, "rows": stop - start})
    return manifests, places


def save_place(consumer: Consumer, places: Mapping[str, int]) -> None:
    """Remember where to start next time."""
    partitions = [TopicPartition(topic(table), 0, place) for table, place in places.items()]
    for saved in consumer.commit(offsets=partitions, asynchronous=False) or []:
        if saved.error:
            raise RuntimeError(f"Could not save the place in {saved.topic}: {saved.error}")


def check_heartbeat(consumer: Consumer) -> None:
    """Fail if Debezium has stopped. Otherwise it would look as if nothing had changed."""
    low, high = _limits(consumer, HEARTBEAT_TOPIC)
    if low == high:
        raise RuntimeError("Debezium has not sent a heartbeat. Check it with: make cdc-status")
    (last,) = read(consumer, HEARTBEAT_TOPIC, high - 1, high)
    sent = datetime.fromtimestamp(_value(last)["ts_ms"] / 1000, UTC)
    if datetime.now(UTC) - sent > MAX_SILENCE:
        raise RuntimeError(
            f"Debezium has been silent since {sent:%Y-%m-%d %H:%M} UTC. "
            "Check it with: make cdc-status"
        )


def find_unread(consumer: Consumer, name: str) -> tuple[int, int]:
    """The first offset not read yet, and the end of the topic as it is now."""
    low, high = _limits(consumer, name)
    (saved,) = consumer.committed([TopicPartition(name, 0)], timeout=WAIT_SECONDS)
    if saved.error:
        raise RuntimeError(f"Could not find the place in {name}: {saved.error}")
    # Below zero means nothing has been saved yet, so start with the first full copy.
    start = max(saved.offset, 0)
    if not low <= start <= high:
        raise LostChangesError(f"{name} holds {low} to {high}, but we need to read from {start}")
    return start, high


def read(consumer: Consumer, name: str, start: int, stop: int) -> Iterator[Message]:
    """Every message from start, up to but not including stop."""
    consumer.assign([TopicPartition(name, 0, start)])
    deadline = time.monotonic() + WAIT_SECONDS
    while start < stop:
        for message in consumer.consume(min(1000, stop - start), timeout=1.0):
            if error := message.error():
                raise RuntimeError(f"Could not read {name}: {error}")
            offset = message.offset()
            if offset != start:
                raise LostChangesError(f"Expected message {start} of {name} but got {offset}")
            yield message
            start += 1
            deadline = time.monotonic() + WAIT_SECONDS
        if start < stop and time.monotonic() > deadline:
            raise TimeoutError(f"No answer from {name} at message {start} of {stop}")


def to_record(message: Message) -> dict[str, Any]:
    """Keep what later steps need from Debezium's message."""
    change = _value(message)
    source = change["source"]
    committed_at = datetime.fromtimestamp(0, UTC) + timedelta(microseconds=source["ts_us"])
    record = {
        # c is created, u updated, d deleted, r read by the first full copy, t table emptied.
        "op": change["op"],
        # The position in the database's log, which puts changes to all tables in order.
        "lsn": source["lsn"],
        "tx_id": source["txId"],
        "committed_at": committed_at.isoformat(timespec="microseconds"),
        "offset": message.offset(),
        "after": change.get("after"),
    }
    if change["op"] == "d":
        # A deleted row has no values after the change, so keep what it was.
        record["before"] = change["before"]
    return record


def _limits(consumer: Consumer, name: str) -> tuple[int, int]:
    """The first offset a topic still holds, and the one its next message will get."""
    limits = consumer.get_watermark_offsets(TopicPartition(name, 0), timeout=WAIT_SECONDS)
    if limits is None:
        raise TimeoutError(f"No answer about {name}")
    return limits


def _value(message: Message) -> dict[str, Any]:
    body = message.value()
    if body is None:
        raise ValueError(f"Message {message.offset()} of {message.topic()} is empty")
    value: dict[str, Any] = json.loads(body)
    return value
