# Rebuild an incremental table

`fct_bookings` and `fct_epos_check_lines` are incremental: each run only processes rows that were loaded in the last few days. All other tables are rebuilt in full every time.

Rebuild one from the start when:

- its logic changed, so that old rows are now wrong;
- its totals no longer agree with the raw data;
- it was deleted.

## Steps

1. Try it on this computer first:

   ```bash
   make dbt-local ONLY=fct_bookings
   ```

2. Pause `transform_dbt` in Airflow, so that they don't both write to the table.
3. Rebuild that one table. This replaces it and runs its tests:

   ```bash
   uv run --directory transform --env-file ../.env dbt build --target dev --full-refresh --select fct_bookings
   ```

4. Switch `transform_dbt` back on, and start it, so that the tables that use this one are rebuilt too.

Always name the table with `--select`. A full rebuild of everything uses a lot of MotherDuck's daily allowance.

**Never delete or rebuild anything in the `snapshots` schema.** It holds history that the sources don't keep, so it can't be made again.

## Check

The number of bookings should match the table it is made from:

```sql
select
    (select count(*) from analytics_dev.marts.fct_bookings) as final_rows,
    (select count(*) from analytics_dev.staging.stg_booking__bookings) as source_rows;
```
