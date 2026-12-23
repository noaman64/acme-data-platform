# Bring back a deleted table

MotherDuck's free plan keeps no older versions, so there is no undo. What to do depends on the kind of table.

First, pause the pipelines that write to it. Then find it here:

| The table was in | Can it be made again? | How |
|---|---|---|
| `analytics_<env>`, in `staging`, `intermediate` or `marts` | Yes | Start `transform_dbt` in Airflow. For `fct_bookings` and `fct_epos_check_lines`, this also rebuilds them from the start, because the table is missing |
| `raw_<env>`, in a source's schema | Yes, from S3 | [Load raw files again](reload-raw-files.md). In dev, files older than 30 days are gone, so [collect them again](backfill-source.md) |
| `raw_dev.truth` | Yes | `make copy-truth` |
| `raw_<env>.ops` | Only new rows | The tables are created again by the next load or check. Their history is lost. See the warning below |
| `analytics_<env>.snapshots` | **No** | See below |

## If `ops.ingestion_runs` was deleted

`ingest_epos` uses it to know which till files are loaded. Without it, the next run loads every file S3 holds again. That is safe but slow, and uses a lot of the daily allowance, so choose a quiet day.

## If a snapshot was deleted

A snapshot records how things were in the past, and the sources only know how things are now. That history can't be made again.

1. Stop. Pause `transform_dbt`, so that it doesn't start a new, empty history.
2. Look for a copy: a file on your computer, or another environment.
3. If there is a copy, load it into a table with the same name and columns before you switch `transform_dbt` back on.
4. If there is no copy, switch it back on. A new history starts today. Tell the people who use `dim_guests`, because older facts will no longer show where a guest lived at the time.

On a paid plan, MotherDuck keeps older versions for a while, and a whole database can be brought back from one. See [MotherDuck's guide to data recovery](https://motherduck.com/docs/concepts/database-and-storage/data-recovery/).

## Afterwards

Check the number of rows, run `transform_dbt`, and switch the pipelines back on. Then find out how it was deleted, and write it up with the [incident template](../incidents/0000-template.md).
