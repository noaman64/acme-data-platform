# Tables were not updated on time

Every final table has a target: it must be updated by a certain time each day, usually 08:00 UTC. The target is `update_by_utc` in `transform/dbt_project.yml`. The pipeline `check_freshness_targets` compares it with the records dbt leaves in S3.

People may be reading yesterday's numbers, so tell them first. The alert names each table and the reason:

| Reason | Meaning | What to do |
|---|---|---|
| `not updated` | dbt did not build it today | Look at today's `transform_dbt` run |
| `a test or the build failed` | dbt tried, but something was wrong | [A pipeline step failed](failed-pipeline.md) |
| `updated late` | It is up to date now | Find out why, if it happens again |

If there is no `transform_dbt` run today, its trigger is missing. It starts when `ingest_frankfurter` finishes, so look at that one first. Also check that neither is paused.

Once the cause is fixed, clear the failed step, or start `transform_dbt` by hand in Airflow. Use Airflow rather than `make dbt-build`, because the check can't see tables built outside Airflow.

## How often are targets met?

```sql
select table_name, count(*) as days, count_if(is_met) as days_met, max(minutes_late) as worst_minutes
from raw_dev.ops.slo_daily
where day > current_date - 30
group by table_name
order by days_met;
```

## What this doesn't check

It checks when a table was built, not how new the data in it is. If a source stops sending, the tables are still rebuilt on time from old data. The last step of `transform_dbt`, `check_freshness`, looks for that.
