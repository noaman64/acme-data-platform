# A day's till sales were loaded with hotels missing

- **Date:** 2026-12-24 and 2026-12-25
- **Severity:** error
- **Status:** fixed
- **Runbook used:** [A pipeline step failed](../runbooks/failed-pipeline.md)

## Summary

The till pipeline loaded whichever files had arrived when it looked. After the computer woke up, it looked while the hotels' files were still arriving. It loaded two of the six hotels, and the dbt tables were then built from them with nothing to say that four were missing.

## Impact

Dev only. On 25 December, 24 December's sales showed 219 bills, when a usual day has about 600. The day before, 23 December's files were missed in the same way and loaded a day late. All the files were safe in S3.

## Timeline

25 December. All times in UTC.

| Time | What happened |
|---|---|
| 11:02:21 | The computer woke up, and the 06:15 run started |
| 11:02:30 | The simulator finished sending the six files |
| 11:02:32 | The pipeline listed the files that had been accepted, and found two for 24 December |
| 11:02:34 | The last file was accepted |
| 11:03 | The dbt pipeline started |
| 11:07 | It failed on another test: four late bar bills had no front desk charge yet, because those charges were saved at 11:02 and belong to the 12:00 load |
| 11:12 | Somebody looking into that test noticed that the day had too few bills |

## Cause

- Nothing checked that every hotel had sent its file. The pipeline only asked what was new.
- Tests look at the rows that are there, so they can't notice rows that never came.
- A run normally starts two hours after the files are sent, which hid the problem.

## What went well, and what didn't

- Late files are found by when they arrived, so the missing ones would have loaded the next day.
- The day was only noticed because another test failed.

## Actions

| Action | Owner | Done? |
|---|---|---|
| Wait up to 45 minutes for every hotel's file, then alert and load the rest | data-platform | Yes |
| Only warn about a few bills without a front desk charge, and still stop at more than 50 | data-platform | Yes |
| Test both the waiting and the list of missing hotels | data-platform | Yes |
