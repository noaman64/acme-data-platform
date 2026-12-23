import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import duckdb
import pytest
from acme_ingestion.core.raw_writer import RawWriter, read_manifest
from acme_ingestion.loaders.duckdb_loader import DuckDBLoader
from acme_ingestion.sources import booking_cdc
from confluent_kafka import Consumer, TopicPartition

from .conftest import BUCKET

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

BOOKINGS = booking_cdc.topic("bookings")
FIRST_COMMIT = datetime(2026, 12, 23, 9, tzinfo=UTC)


class FakeMessage:
    def __init__(self, topic: str, offset: int, value: Any) -> None:
        self._topic, self._offset, self._value = topic, offset, json.dumps(value).encode()

    def topic(self) -> str:
        return self._topic

    def offset(self) -> int:
        return self._offset

    def value(self) -> bytes:
        return self._value

    def error(self) -> None:
        return None


class FakeRedpanda:
    """Holds messages in memory and answers the way a real consumer does."""

    def __init__(self) -> None:
        self.topics: dict[str, list[FakeMessage]] = {
            booking_cdc.topic(table): [] for table in booking_cdc.TABLES
        }
        self.saved: dict[str, int] = {}
        self.first_kept = 0
        self.position = ("", 0)
        self.heartbeat(datetime.now(UTC))

    def heartbeat(self, moment: datetime) -> None:
        name = booking_cdc.HEARTBEAT_TOPIC
        self.topics[name] = [FakeMessage(name, 0, {"ts_ms": moment.timestamp() * 1000})]

    def change(self, op: str, after: Any, before: Any = None) -> None:
        messages = self.topics[BOOKINGS]
        number = len(messages)
        committed = FIRST_COMMIT + timedelta(minutes=number)
        source = {"lsn": 100 + number, "txId": 7, "ts_us": int(committed.timestamp() * 1e6)}
        value = {"op": op, "before": before, "after": after, "source": source}
        messages.append(FakeMessage(BOOKINGS, number, value))

    # The parts of a real consumer that we use.

    def get_watermark_offsets(self, partition: TopicPartition, timeout: float) -> tuple[int, int]:
        low = self.first_kept if partition.topic == BOOKINGS else 0
        return low, len(self.topics[partition.topic])

    def committed(self, partitions: list[TopicPartition], timeout: float) -> list[TopicPartition]:
        return [TopicPartition(p.topic, 0, self.saved.get(p.topic, -1001)) for p in partitions]

    def assign(self, partitions: list[TopicPartition]) -> None:
        self.position = (partitions[0].topic, partitions[0].offset)

    def consume(self, count: int, timeout: float) -> list[FakeMessage]:
        name, start = self.position
        self.position = (name, start + count)
        return self.topics[name][start : start + count]

    def commit(self, offsets: list[TopicPartition], asynchronous: bool) -> list[TopicPartition]:
        self.saved |= {p.topic: p.offset for p in offsets}
        return offsets


class Pipeline:
    def __init__(self, s3: "S3Client") -> None:
        self.redpanda = FakeRedpanda()
        self.consumer = cast(Consumer, self.redpanda)
        self.s3 = s3
        self.writer = RawWriter(s3, BUCKET, code_version="test")
        self.db = duckdb.connect()
        self.db.execute("ATTACH ':memory:' AS raw_test")
        self.loader = DuckDBLoader(self.db, "raw_test", s3, BUCKET)

    def run(self, run_id: str, *, save: bool = True) -> list[str]:
        manifests, places = booking_cdc.extract_changes(self.consumer, self.writer, run_id)
        for key in manifests:
            manifest = read_manifest(self.s3, BUCKET, key)
            self.loader.load_batch(manifest)
            self.loader.check_batch(manifest)
        if save:
            booking_cdc.save_place(self.consumer, places)
        return manifests

    def loaded(self) -> list[Any]:
        return self.db.execute(
            """SELECT (record->>'offset')::INT, record->>'op', _run_id
                FROM raw_test.booking_cdc.bookings ORDER BY ALL"""
        ).fetchall()


@pytest.fixture
def pipeline(s3: "S3Client") -> Pipeline:
    return Pipeline(s3)


def test_each_change_is_loaded_once(pipeline: Pipeline) -> None:
    pipeline.redpanda.change("r", {"id": 1})
    pipeline.run("run1")
    pipeline.redpanda.change("u", {"id": 1})
    pipeline.run("run2")
    assert pipeline.run("run3") == []  # nothing new
    assert pipeline.loaded() == [(0, "r", "run1"), (1, "u", "run2")]


def test_a_run_that_fails_before_saving_its_place_is_replaced(pipeline: Pipeline) -> None:
    pipeline.redpanda.change("c", {"id": 1})
    pipeline.run("run1", save=False)
    pipeline.redpanda.change("u", {"id": 1})
    pipeline.run("run2")
    assert pipeline.loaded() == [(0, "c", "run2"), (1, "u", "run2")]


def test_a_large_copy_is_split_into_batches(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(booking_cdc, "BATCH_SIZE", 2)
    for number in range(5):
        pipeline.redpanda.change("r", {"id": number})
    manifests = pipeline.run("run1")
    assert [key.split("/")[-2] for key in manifests] == [
        "20261223T090000Z__000000000000",
        "20261223T090200Z__000000000002",
        "20261223T090400Z__000000000004",
    ]
    assert len(pipeline.loaded()) == 5


def test_a_new_copy_does_not_replace_the_old_history(pipeline: Pipeline) -> None:
    """If Redpanda is ever rebuilt, its offsets start from 0 again."""
    pipeline.redpanda.change("c", {"id": 1})
    pipeline.redpanda.change("d", None, before={"id": 1})
    pipeline.run("run1")
    second = Pipeline(pipeline.s3)
    second.db, second.loader = pipeline.db, pipeline.loader
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(f"{__name__}.FIRST_COMMIT", FIRST_COMMIT + timedelta(days=3))
        second.redpanda.change("r", {"id": 2})
    second.run("run2")
    assert pipeline.loaded() == [(0, "c", "run1"), (0, "r", "run2"), (1, "d", "run1")]


def test_a_delete_keeps_the_old_row(pipeline: Pipeline) -> None:
    pipeline.redpanda.change("d", None, before={"id": 1, "status": "pending"})
    (message,) = booking_cdc.read(pipeline.consumer, BOOKINGS, 0, 1)
    assert booking_cdc.to_record(message) == {
        "op": "d",
        "lsn": 100,
        "tx_id": 7,
        "committed_at": "2026-12-23T09:00:00.000000+00:00",
        "offset": 0,
        "after": None,
        "before": {"id": 1, "status": "pending"},
    }


def test_changes_that_are_gone_are_an_error(pipeline: Pipeline) -> None:
    for number in range(3):
        pipeline.redpanda.change("c", {"id": number})
    pipeline.redpanda.first_kept = 1
    with pytest.raises(booking_cdc.LostChangesError, match="need to read from 0"):
        pipeline.run("run1")


def test_a_place_past_the_end_is_an_error(pipeline: Pipeline) -> None:
    """This happens if the topics were deleted but the saved places were not."""
    pipeline.redpanda.saved[BOOKINGS] = 5
    with pytest.raises(booking_cdc.LostChangesError):
        pipeline.run("run1")


def test_a_silent_debezium_is_an_error(pipeline: Pipeline) -> None:
    pipeline.redpanda.heartbeat(datetime.now(UTC) - timedelta(minutes=11))
    with pytest.raises(RuntimeError, match="silent"):
        pipeline.run("run1")
    pipeline.redpanda.topics[booking_cdc.HEARTBEAT_TOPIC] = []
    with pytest.raises(RuntimeError, match="heartbeat"):
        pipeline.run("run1")
