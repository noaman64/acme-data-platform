# Every load failed in dev after the load records got new columns

- **Date:** 2026-12-23
- **Severity:** error
- **Status:** fixed
- **Runbook used:** [A pipeline step failed](../runbooks/failed-pipeline.md)

## Summary

A new version of the loader was tried against dev before it was merged. It added five columns to `ops.ingestion_runs`, the table that records each load. The version already running in dev filled that table by column position, so from then on every one of its loads failed.

## Impact

Dev only. Three hours of front desk data (13:00 to 16:00) and two runs of booking changes were not loaded on time. Nothing was lost or wrong: the files were safe in S3, and the tables kept their last good data.

## Timeline

All times in UTC.

| Time | What happened |
|---|---|
| 14:00 | The first front desk load failed: `table "ingestion_runs" has 18 columns but 13 values were supplied` |
| 14:10 | It failed for the fourth and last time. In dev, alerts only go to the log, and nobody was reading it |
| 16:31 | The new version was put in the folder that dev reads its code from, to merge it. Loads worked again from the next try |
| 16:32 | The booking pipeline caught up by itself, because each run reads everything since the last good one |
| 17:13 | Somebody looking at the run history for another reason noticed the failed front desk runs |
| 17:14 | The three failed runs were cleared, and loaded in under a minute |

## Cause

- `INSERT INTO table VALUES (...)` relies on the number and order of the columns. Any extra column breaks it.
- Work in progress shares dev's warehouse with the pipelines that run there.
- The same thing would have happened in prod after going back to an earlier version, because going back doesn't remove columns.

## What went well, and what didn't

- Nothing was lost, and the runbook's steps put it right quickly.
- It went unnoticed for three hours, because dev's alerts aren't sent to anyone.

## Actions

| Action | Owner | Done? |
|---|---|---|
| Name the columns in every insert the loader makes | data-platform | Yes |
| Test that loads still work when tables have columns from a newer version | data-platform | Yes |
| Look at dev's failed runs each morning | data-platform | |
