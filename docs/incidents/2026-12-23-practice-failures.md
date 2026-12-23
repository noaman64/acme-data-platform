# Practice failures

Six things were broken on purpose in dev, to see if the platform notices and recovers. All times are in UTC, on 2026-12-23.

| What was broken | What happened | Verdict |
|---|---|---|
| [A source's web service was off](#a-web-service-was-off) | Recovered by itself on the last try | Good |
| [A login was refused](#a-login-was-refused) | Clear error, and an alert after 10½ minutes | Good |
| [Change capture was off](#change-capture-was-off) | Noticed by the next run, then recovered by itself. No changes lost | Good |
| [The same data arrived twice](#the-same-data-arrived-twice) | No duplicates | Good |
| [A source added a column](#a-source-added-a-column) | Kept, and an alert was sent | Good |
| [A burst of bad data](#a-burst-of-bad-data) | **Nothing noticed** | Fixed |

## A web service was off

The three pretend companies' web services were stopped at 17:15, and `ingest_loyalty` was started. It tried at 17:15, 17:18 and 17:21, waiting longer each time. The services came back at 17:26:17. The fourth try worked, and the data was loaded by 17:26:53. Nobody had to do anything.

The four tries cover about 11 minutes. After a longer outage there is an alert, and [the failed step has to be cleared](../runbooks/failed-pipeline.md#put-it-right).

## A login was refused

The front desk database was told to refuse the pipeline's user at 17:15. Each try failed with `role "pms_reader" is not permitted to log in`, and the alert came at 17:26:01. The login was allowed again at 17:26:17. After clearing the failed step, the run finished at 17:26:39.

Trying again can't fix a refused login, so the ten minutes of tries only delay the alert. That is a fair price, because a database that is restarting can give the same kind of error.

**Changed:** the runbook now lists this error.

## Change capture was off

Debezium was stopped from 17:15:21 to 17:30:33. The hourly run at 17:30 noticed within three seconds: `Debezium has been silent since 2026-12-23 17:15 UTC`. Without that check, it would have looked as if nobody had booked anything.

Debezium was started again before the tries ran out, and the run finished at 17:34:34. It was only off for 15 minutes, but a whole night works the same way: the database keeps its log until Debezium returns, up to 2 GB. The alert would come about ten minutes after the first failed run.

Afterwards every record in the four booking tables was compared with the warehouse. The 28 changes made while Debezium was off had all arrived, none twice, and nothing was missing or out of date.

## The same data arrived twice

One day of exchange rates was loaded twice more. The table held exactly the same rows each time. Only the record of loads grew, by one entry per load, which is what it is for.

## A source added a column

The tills started sending tips, in a new column called `tip_pence`. The files were accepted, the column was kept in the raw table, and an alert named it: `New column in epos.check_lines`. The dbt models were then changed to use it, and days loaded before show an empty tip.

## A burst of bad data

300 bills with nothing but negative quantities were added to a local copy of the till data. All 118 checks passed. One restaurant's sales for the day fell by £5,310, and that would have reached the reports.

Negative quantities are normal on their own, because they take an item off a bill. So a rule that refuses them would be wrong. What can't happen is a whole bill that comes to less than nothing.

**Changed:** a new test, `till_bills_are_never_negative`. With the same bad data, it fails and the final till tables are not rebuilt. None of the real bills in two years break it.

A first version checked each item on a bill. It was wrong about one real bill, where an item was entered under an unknown code and taken off under its real one. Trying a new rule on all of the history first is worth it.
