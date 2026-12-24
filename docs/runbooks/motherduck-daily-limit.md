# MotherDuck's daily limit is used up

MotherDuck's free plan allows a small amount of computing each day, about 20 minutes. All environments, reports and people share it.

## Signs

- A warning: `You've reached the daily compute limit for this plan`.
- Queries become much slower.
- Saving even a small table takes seconds.
- Airflow steps run out of time, and pipelines are late.

Nothing is lost. Data is still collected and saved to S3. Only the warehouse is behind.

## What to do now

1. Stop using it for anything that can wait: `make dbt-build`, reports, and queries by hand.
2. In Airflow, pause `transform_dbt`, which uses the most. Its tables stay as they were, so tell the people who use them.
3. Leave the `ingest_` pipelines on if they still finish. If they keep running out of time, pause them too. Most catch up on missed runs after you switch them on. `ingest_epos` and `ingest_booking_cdc` read everything since their last run instead.
4. Work on this computer, which is free. If you already have a copy of the raw tables, use it:

   ```bash
   make dbt-local                     # build and test everything
   make dbt-local ONLY=fct_bookings+  # one table and what depends on it
   ```

   `make copy-raw` makes or refreshes that copy. It reads all of dev's raw tables from MotherDuck, so wait until the allowance is back.

## When the allowance is back

1. Run one small pipeline, such as `ingest_frankfurter`, and check that loading takes its usual time.
2. Switch the other pipelines back on, a few at a time, and `transform_dbt` last.
3. Clear any steps that failed.

## Stop it happening again

- Try changes with `make dbt-local`, not `make dbt-build`.
- Every query costs at least one second, however small. Prefer one check that reads a table once to many checks that each read it.
- Don't run a full rebuild on the same day as loading a lot of past data.
- Find out what used it. This shows which loads had the most rows:

  ```sql
  select source, entity, count(*) as loads, sum(rows_loaded) as rows
  from raw_dev.ops.ingestion_runs
  where recorded_at > now() - interval 1 day
  group by all
  order by rows desc;
  ```
