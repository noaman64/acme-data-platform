# A pipeline is late

A run has not finished by its deadline. It may still finish by itself.

1. Open Airflow and look at the run named in the alert.

| What you see | What to do |
|---|---|
| A step is red | [A pipeline step failed](failed-pipeline.md) |
| A step is waiting to try again | Read its log to see why the first try failed |
| A step is running for much longer than usual | It may be [MotherDuck's daily limit](motherduck-daily-limit.md) |
| Steps are waiting, and nothing is running | See step 2 |
| The run has finished | Nothing to fix. If it happens often, find out which step has become slower |

2. Steps wait when something is full or switched off. Check that every part of Airflow is healthy, then look at the pools, which limit how many steps use something at once:

   ```bash
   docker compose -p acme-dev ps
   docker exec acme-dev-scheduler-1 airflow pools list
   ```

   Only one step at a time may write to the raw tables (`warehouse_load`), so one slow load holds up the others.

After Airflow has been off, many runs start at once to catch up, and some will be late. That is normal.
