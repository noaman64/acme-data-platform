# Change data capture

Records every insert, update and delete on the online booking platform, in order, without slowing the platform down. The pipelines then copy the changes into the warehouse.

```text
booking database's own log  ->  Debezium  ->  Redpanda  ->  ingest_booking_cdc (Airflow)  ->  S3  ->  warehouse
```

| Part | What it does |
|---|---|
| Debezium | Reads the database's log and turns each change into a message. It runs inside Kafka Connect, the `connect` container |
| Redpanda | Keeps the messages in order, one topic per table, for as many readers as needed. It works like Kafka but needs less memory |

## How to run

You need Docker and the source databases (`make sources-up`). Together these need about 1.5 GB of memory.

```bash
make cdc-up
make cdc-status
```

The first start copies every existing row. After that, only changes are sent. `make cdc-down` stops it and keeps the changes.

The settings are in `booking.json`. It only names the password, and Debezium reads the real one from its environment.

## What a change looks like

This is how it is saved in S3 and in `raw_<env>.booking_cdc`:

| Field | Meaning |
|---|---|
| `op` | `c` created, `u` updated, `d` deleted, `r` read by a full copy, `t` the whole table was emptied |
| `lsn` | The position in the database's log. For changes to the same row, a higher number is newer |
| `tx_id` | Changes with the same number were saved together |
| `committed_at` | When the change was saved. For `r`, when the copy was made |
| `offset` | The message's number in its topic |
| `after` | The row after the change. Empty for a delete |
| `before` | The deleted row. Only there for `d` |

## Things to know

- **A change can arrive twice**, for example after a crash, but is never skipped. Later steps remove repeats using `lsn` and `offset`.
- **Each environment keeps its own place**, so dev, uat and prod each read every change.
- **Redpanda never deletes changes**, so a new environment can start from the beginning.
- **If this is off for too long, it loses its place.** The database holds on to 2 GB of its log, then lets go. Debezium then stops with an error instead of leaving a gap, and any `ingest_booking_cdc` run that starts more than 10 minutes later fails too.

## If it loses its place

`make cdc-status` shows `no longer available on the server`. Make a new full copy:

```bash
make cdc-recopy
```

The old history is kept, but changes made during the gap can't be recovered. A row deleted in the gap gets no `d` message: it is simply missing from the new copy's `r` rows.

## How to test

This starts temporary copies of everything, stops Debezium suddenly, makes it lose its place, and checks the results. It takes about 90 seconds:

```bash
make test-cdc
```
