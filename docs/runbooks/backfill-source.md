# Collect past days again

Use this when days or hours are missing from a source, or were collected wrongly. If S3 already has the right files, [load them again](reload-raw-files.md) instead, which doesn't ask the source.

Loading a lot of past data uses much of MotherDuck's daily allowance. Do it in parts, on a day when nothing else needs it.

Collecting a period again replaces the rows from the same period. It never adds them twice.

## A few days

Airflow can run past periods again. First see what it would do:

```bash
docker exec acme-dev-scheduler-1 airflow backfill create --dag-id ingest_frankfurter \
  --from-date 2026-12-20 --to-date 2026-12-22 --reprocess-behavior completed --dry-run
```

Then run it without `--dry-run`. `completed` runs every period again. Use `failed` for only the missing and failed ones.

| Pipeline | Can past periods be collected? |
|---|---|
| `ingest_frankfurter`, `ingest_open_meteo` | Yes |
| `ingest_procurement`, `ingest_workforce` | Yes |
| `ingest_pms` | Partly. It only finds rows that have not changed since. Newer versions are in later hours |
| `ingest_loyalty` | No need. Every run collects the whole list, so run it once |
| `ingest_booking_cdc` | No need. Every run reads everything since the last one |
| `ingest_epos` | No need. Every run finds the files not loaded yet. If a file is missing, ask for it to be sent again |

## Months

These copy the past from your computer, a month at a time, into the environment named in `.env`. `END` is not included:

```bash
make copy-pms START=2026-10-01 END=2026-12-01
make copy-company SOURCE=workforce START=2026-10-01 END=2026-12-01
make copy-weather START=2026-10-01 END=2026-12-01
```

For exchange rates, use `make extract` and then `make load`, with `SOURCE=frankfurter ENTITY=rates` and the same `START` and `END`.

## Check

```sql
select window_start, status, rows_loaded
from raw_dev.ops.ingestion_runs
where source = 'frankfurter' and recorded_at > now() - interval 1 day
order by window_start;
```

Then start `transform_dbt` in Airflow. Old dates in `fct_bookings` and `fct_epos_check_lines` are picked up too, because those go by when a row was loaded.
