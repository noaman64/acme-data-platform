"""Change data capture with a real database, Debezium and Redpanda.

"make test-cdc" starts temporary copies of all three first. The tests run in order, and
each carries on from the one before.
"""

import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from acme_ingestion.sources import booking_cdc
from confluent_kafka import Consumer, KafkaException

CONNECT = os.environ["CONNECT_CONTAINER"]
SETTINGS = Path(__file__).parents[1] / "booking.json"
SCRIPT = Path(__file__).parents[3] / "scripts" / "cdc.sh"
CONNECTOR = "http://localhost:8083/connectors/booking"
WAIT_SECONDS = 90


def login(user: str, name: str) -> psycopg.Connection[Any]:
    return psycopg.connect(
        host="127.0.0.1",
        port=os.environ["SOURCE_DBS_PORT"],
        dbname="booking",
        user=user,
        password=os.environ[f"{name}_PASSWORD"],
        autocommit=True,
    )


@pytest.fixture(scope="module")
def database() -> Iterator[psycopg.Connection[Any]]:
    with login("simulator", "SIMULATOR") as connection:
        yield connection


@pytest.fixture(scope="module")
def consumer() -> Iterator[Consumer]:
    consumer = booking_cdc.open_consumer(f"localhost:{os.environ['KAFKA_PORT']}", "test")
    yield consumer
    consumer.close()


def docker(*command: str, text: str = "") -> str:
    result = subprocess.run(["docker", *command], input=text, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def connect_api(*options: str, text: str = "") -> str:
    curl = ["curl", "--silent", "--show-error", "--fail-with-body"]
    return docker("exec", "-i", CONNECT, *curl, *options, text=text)


def wait_for(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        if found := check():
            return found
        assert time.monotonic() < deadline, "Waited too long"
        time.sleep(1)


def add_account(database: psycopg.Connection[Any], name: str) -> str:
    account = str(uuid4())
    database.execute(
        "INSERT INTO accounts (account_id, first_name) VALUES (%s, %s)", [account, name]
    )
    return account


def new_changes(consumer: Consumer, count: int) -> list[tuple[str, str]]:
    """Wait for this many new changes to accounts, then save the place."""

    def unread() -> tuple[int, int] | None:
        try:
            start, stop = booking_cdc.find_unread(consumer, booking_cdc.topic("accounts"))
        except KafkaException:  # the topic is made when the first change arrives
            return None
        return (start, stop) if stop - start >= count else None

    start, stop = wait_for(unread)
    messages = booking_cdc.read(consumer, booking_cdc.topic("accounts"), start, stop)
    records = [booking_cdc.to_record(message) for message in messages]
    booking_cdc.save_place(consumer, {"accounts": stop})
    return [(r["op"], (r["after"] or r["before"])["first_name"]) for r in records]


def test_starts_with_a_copy_of_what_is_there(
    database: psycopg.Connection[Any], consumer: Consumer
) -> None:
    add_account(database, "Before")
    options = ["-X", "PUT", "-H", "Content-Type: application/json", "--data-binary", "@-"]
    connect_api(*options, f"{CONNECTOR}/config", text=SETTINGS.read_text())
    assert new_changes(consumer, 1) == [("r", "Before")]


def test_every_kind_of_change_arrives_in_order(
    database: psycopg.Connection[Any], consumer: Consumer
) -> None:
    account = add_account(database, "First")
    database.execute("UPDATE accounts SET first_name = 'Second' WHERE account_id = %s", [account])
    database.execute("DELETE FROM accounts WHERE account_id = %s", [account])
    assert new_changes(consumer, 3) == [("c", "First"), ("u", "Second"), ("d", "Second")]


def place_is_saved() -> bool:
    """Whether Debezium has written down how far it got since its first full copy."""
    saved = json.loads(connect_api(f"{CONNECTOR}/offsets"))
    return any("lsn_commit" in place["offset"] for place in saved["offsets"])


def test_changes_made_while_debezium_is_down_are_not_lost(
    database: psycopg.Connection[Any], consumer: Consumer
) -> None:
    wait_for(place_is_saved)
    docker("kill", CONNECT)
    for name in ("One", "Two", "Three"):
        add_account(database, name)
    docker("start", CONNECT)
    found = new_changes(consumer, 3)
    # Some may arrive twice after a sudden stop, but none may be missing.
    assert list(dict.fromkeys(found)) == [("c", "One"), ("c", "Two"), ("c", "Three")]


def test_debezium_says_it_is_alive(consumer: Consumer) -> None:
    def heard() -> bool:
        try:
            booking_cdc.check_heartbeat(consumer)
        except (KafkaException, RuntimeError):
            return False
        return True

    assert wait_for(heard)


def test_password_is_not_in_the_settings_or_logs() -> None:
    password = os.environ["BOOKING_CDC_PASSWORD"]
    settings = connect_api(f"{CONNECTOR}/config")
    assert json.loads(settings)["database.password"] == "${env:BOOKING_CDC_PASSWORD}"
    logs = subprocess.run(["docker", "logs", CONNECT], capture_output=True, text=True)
    assert password not in logs.stdout + logs.stderr


def test_a_lost_place_is_an_error_until_a_new_copy_is_made(
    database: psycopg.Connection[Any], consumer: Consumer
) -> None:
    """Postgres drops Debezium's place if it is away too long."""
    wait_for(place_is_saved)
    docker("stop", CONNECT)
    drop = "SELECT pg_drop_replication_slot('booking_cdc')"
    docker("exec", os.environ["DATABASE_CONTAINER"], "psql", "-U", "postgres", "-c", drop)
    add_account(database, "Missed")
    docker("start", CONNECT)

    def stopped() -> bool:
        try:
            return "no longer available on the server" in connect_api(f"{CONNECTOR}/status")
        except AssertionError:  # Connect has not finished starting
            return False

    wait_for(stopped)
    start, stop = booking_cdc.find_unread(consumer, booking_cdc.topic("accounts"))
    assert start == stop, "it carried on after losing changes"

    subprocess.run([SCRIPT, "recopy"], check=True)
    names = ["Before", "Missed", "One", "Three", "Two"]
    assert sorted(new_changes(consumer, 5)) == [("r", name) for name in names]
