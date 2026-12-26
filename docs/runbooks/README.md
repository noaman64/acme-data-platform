# Runbooks

Step-by-step help for known problems. Every alert links to one of these. If an alert sent you to this page, start with the table below.

The commands use dev. For another environment, put `uat` or `prod` in place of `dev`, including in names such as `acme-dev-scheduler-1`.

## Alerts

| Alert | How serious | Runbook |
|---|---|---|
| A step failed | Error | [A pipeline step failed](failed-pipeline.md) |
| A run is late | Warning | [A pipeline is late](late-pipeline.md) |
| Tables not updated on time | Error | [Tables were not updated on time](late-tables.md) |
| New column in a source | Warning | [When a source changes](new-source.md#when-a-source-changes) |
| Old files not deleted | Warning | [Old files are still in S3](old-files.md) |
| Till file rejected | Warning | Ask the hotel to send the file again. The alert says what was wrong with it |
| A message from AWS itself, with `till-inbox` in it and no severity | Error | The function that checks till files failed three times. Its log in CloudWatch says why. The file is still in the inbox, so [send it again](../../services/simulator/README.md#till-files) once the cause is fixed |

- **Error**: data is missing or wrong. Look today.
- **Warning**: nothing is broken yet. Look when you have time.

The owner named in an alert is the team that looks into it. That is `data-platform` for everything.

## Problems

| Problem | Runbook |
|---|---|
| Everything on MotherDuck is suddenly slow | [MotherDuck's daily limit is used up](motherduck-daily-limit.md) |
| Booking changes have stopped arriving, or are far behind | [Booking changes are behind](booking-changes-behind.md) |
| Days are missing from a source | [Collect past days again](backfill-source.md) |
| A raw table is damaged or empty, but S3 has the files | [Load raw files again](reload-raw-files.md) |
| `fct_bookings` or `fct_epos_check_lines` is wrong for old dates | [Rebuild an incremental table](rebuild-incremental-table.md) |
| A release to prod went wrong | [Go back to an earlier version](rollback.md) |
| A table was deleted | [Bring back a deleted table](restore-deleted-table.md) |

## Regular jobs

| Job | Runbook |
|---|---|
| Collecting data from somewhere new | [Add a new source](new-source.md) |
| Taking new work to uat and prod | [Release a version](release.md) |
| Every 90 days, or after a leak | [Replace the Airflow access key](replace-airflow-key.md) |
| Every 90 days, or after a leak | [Replace the MotherDuck token](replace-motherduck-token.md) |

After a serious problem, write down what happened using the [incident template](../incidents/0000-template.md).
