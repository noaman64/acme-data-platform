# Load raw files again

Use this when a raw table in the warehouse is damaged, empty or deleted, but S3 still has the files. Nothing is collected from the source again.

## One table

This loads everything S3 holds for one table, into the environment named in `.env`:

```bash
make reload SOURCE=pms ENTITY=stays
```

`SOURCE` and `ENTITY` are the raw table's schema and name. So `raw_dev.pms.stays` is `SOURCE=pms ENTITY=stays`.

It is safe to repeat, because each batch replaces its own earlier rows. For lists that are read whole each time, such as loyalty members, it loads only the newest copy. Older copies may include people who have asked to be deleted.

It can load months of data, so it can use much of MotherDuck's daily allowance.

**dev only keeps raw files for 30 days.** For anything older, [collect it again](backfill-source.md). uat and prod keep them all.

## One run

In Airflow, open the run, choose its `load` step and press **Clear**, with **Downstream** switched on. Don't clear `extract`, which would ask the source again. This works for runs from the last 90 days, because Airflow's older records are deleted.

## Check

Compare the table with the number of rows the files should have:

```sql
select count(*) from raw_dev.pms.stays;

select sum(rows_loaded)
from (
    select rows_loaded from raw_dev.ops.ingestion_runs
    where source = 'pms' and entity = 'stays' and status = 'loaded'
    qualify row_number() over (partition by batch_id order by recorded_at desc) = 1
);
```

The two numbers should match, unless dev's older files were already gone. This doesn't work for lists that are read whole, because their older rows are removed.
