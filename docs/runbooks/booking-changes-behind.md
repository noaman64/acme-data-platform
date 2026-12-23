# Booking changes are behind

Changes on the booking platform travel through three parts. Any of them can stop:

```text
booking database  ->  Debezium  ->  Redpanda  ->  ingest_booking_cdc (Airflow)
```

## Find which part is behind

```bash
make cdc-status
docker exec acme-cdc-redpanda-1 rpk group describe acme-dev
```

The first command shows Debezium's state, and how much of the database's log it still has to read. In the second, `LAG` is how many changes Airflow has not read yet.

| What you see | What it means | What to do |
|---|---|---|
| The first command can't connect | Debezium is off | Run `make cdc-up`. It carries on from where it stopped |
| `no longer available on the server`, or `wal_status` is `lost` | Debezium was off for so long that the database deleted changes it needed | [Make a new full copy](#make-a-new-full-copy) |
| Debezium is `RUNNING`, and `LAG` is high | Airflow is behind | [Let Airflow catch up](#let-airflow-catch-up) |
| Airflow's log says `LostChangesError` | Redpanda no longer has the next change Airflow needs | [Redpanda lost changes](#redpanda-lost-changes) |

The database keeps up to 2 GB of its log while Debezium is off. After that it deletes the oldest part, so start Debezium again soon.

## Let Airflow catch up

Each run reads everything since the last successful one, so one good run is enough. Fix the cause of the failure, check that `ingest_booking_cdc` is not paused, and start it.

It saves its place last, after checking the load. If a run stops halfway, the next one reads the same changes again and replaces them. dbt removes any change that arrives twice.

## Make a new full copy

```bash
make cdc-recopy
```

This starts a new slot, which is the database's bookmark for Debezium, and copies every table again. Then start `ingest_booking_cdc`.

The old history is kept. Changes made during the gap can't be recovered, only how each row looks now. A row deleted in the gap is simply missing from the new copy. Write down when the gap started and ended, for anyone who uses the history.

## Redpanda lost changes

Redpanda never deletes changes, so this means that its storage was removed or damaged. The place Airflow saved no longer matches what Redpanda holds. Don't move Airflow's place by hand before you know why, because that can skip changes without anyone noticing. Look at Redpanda's own log first:

```bash
docker logs --tail 100 acme-cdc-redpanda-1
```

Everything already loaded is safe in S3 and in the warehouse.

## Check

- `make cdc-status` shows `RUNNING`, and only a little waiting to be read.
- `LAG` is close to 0 after the next run.
- New changes are arriving:

  ```sql
  select max(_loaded_at) from raw_dev.booking_cdc.bookings;
  ```
