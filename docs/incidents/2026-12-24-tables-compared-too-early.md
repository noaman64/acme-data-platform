# The dbt pipeline failed because tables were compared too early

- **Date:** 2026-12-24
- **Severity:** error
- **Status:** fixed
- **Runbook used:** [A pipeline step failed](../runbooks/failed-pipeline.md)

## Summary

Some dbt tests compare one table with others, such as the daily profit table with the invoices and shifts behind it. Each table is its own step in Airflow, and dbt ran these tests as soon as any one of the tables was built. The others still held the day before's rows, so the tests failed although nothing was wrong with the data.

## Impact

Dev only. Room nights, daily profit and the two guest tables were not rebuilt, and kept their last good rows. The repeated tries also helped to use up MotherDuck's daily limit.

## Timeline

All times in UTC.

| Time | What happened |
|---|---|
| 11:48 | The computer had been asleep overnight. It woke up, and the day's run started |
| 12:33 | After a restart, the steps ran again. The test that adds up guests' bills failed once, while missed front desk data was still loading, then passed |
| 12:34 | `every_booking_and_night_is_kept` failed for the first time, after room nights were worked out but before the final table was rebuilt |
| 12:34 | The list of restaurants and bars failed to load once: `No files found`, in a temporary folder that belonged to another step |
| 12:37 | `pnl_adds_up_to_the_facts` failed after the invoices were rebuilt, for the same reason |
| 12:38 | MotherDuck's daily limit was reached. The first table failed for the third and last time, so the tables after it were not built |

## Cause

- By default, dbt runs a test when any table it reads is selected. That is safe when one dbt command builds everything, because dbt then waits for all of them. It is not safe with one command per table.
- Trying again could not help: the other tables were waiting for the step that kept failing.
- The missing file had another cause. Steps shared dbt's saved copy of the project, which remembers the temporary folder of the step that saved it.

## What went well, and what didn't

- Tables that depended on a failed step kept their last good rows.
- The tests passed on this computer and in the pull request checks, because both build everything with one command.

## Actions

| Action | Owner | Done? |
|---|---|---|
| Run the 29 tests that compare tables in one step, after every table is built | data-platform | Yes |
| Stop steps sharing dbt's saved copy of the project | data-platform | Yes |
| Test both in the pipeline tests | data-platform | Yes |
| Bring down how much of MotherDuck's daily limit a full run uses | data-platform | |
