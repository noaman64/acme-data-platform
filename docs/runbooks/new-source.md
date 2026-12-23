# Add a new source

Use this list when the platform has to collect data from somewhere new. Copy the existing source that is most like yours:

| The new source is | Copy | How it finds changes |
|---|---|---|
| A web service | `sources/companies.py` (often only new settings) | A "changed since" filter, or a full copy |
| A public web service with a value per day | `sources/frankfurter.py` or `sources/open_meteo.py` | Asks for each day, and again if days are corrected later |
| A database we can read | `sources/pms.py` | Each row's `updated_at`, and a weekly list of IDs to find deleted rows |
| A database whose every change matters | `sources/booking_cdc.py` | The database's own log, through Debezium |
| Files sent to us | `sources/epos.py` | A Lambda function runs when a file arrives |

## Before writing code

Find out, and write at the top of the source's file:

- what identifies a record, and whether an ID is ever used again;
- how to tell what changed, and whether deletions can be seen;
- how late data arrives, and whether old data is corrected;
- time zones, and the units for money;
- how many requests are allowed, and what the licence says;
- whether it holds personal details. If so, how a person's data is removed.

## Steps

1. **Collect.** Add a file in `ingestion/src/acme_ingestion/sources/`. Save records exactly as they arrive, through `RawWriter`. Name each batch after what it covers, never after the time it ran, so that running it again replaces it.
2. **Check.** Describe a record with a pydantic model: only the fields we depend on, with `extra="allow"` so that a new field doesn't stop loading. Call `write_rejected`, then `require` with the largest share of bad records you accept, then `write`.
3. **Decide what "no records" means.** No exchange rates on a Sunday is normal. No bookings in an hour is not.
4. **Test.** Cover at least: a good batch, a bad record, too many bad records, running the same batch three times, and a new column.
5. **Keep secrets out of the code.** Add the login to `scripts/create_airflow_secrets.sh`, which saves it in AWS. Changing what a login can reach needs a review.
6. **Schedule.** Add a file in `orchestration/dags/`. `make test-dags` fails if it has no owner, tags, description, retries, time limit, alert or deadline. Give the source its own pool in `orchestration/docker-compose.yaml`, so we never send it too many requests.
7. **Load the past.** Add a command like `make copy-company`, and load at least 30 days in dev. Compare the number of records, and one total such as money, with the source.
8. **Describe it to dbt.** In `transform/models/staging/`, add the source with a freshness check, and a staging model that keeps the newest copy of each record. Add a description and tests for its key.
9. **Document it.** Add a row to the table in `orchestration/README.md`, and the command to `ingestion/README.md`.
10. **Release.** Run it in dev for a few days, then load the past in uat and prod.

## Check that it works

```sql
select entity, status, rows_extracted, rows_rejected, rows_loaded, bytes, extract_seconds, load_seconds
from raw_dev.ops.ingestion_runs
where source = 'your_source' and recorded_at > now() - interval 1 day
order by recorded_at;
```

Then run the same day again. The raw table should hold the same number of rows as before.

## When a source changes

**A new column.** Loading carries on, because raw tables keep everything. The first batch that has it sends the alert "New column in ...". Decide with the people who use the data whether the staging model should include it. The values are already in the raw table, so nothing has to be collected again.

**A column is missing, or its values have changed.** The check refuses the records, and the batch fails if there are too many. Earlier data stays as it was. Rejected records are kept for 30 days in `quarantine/` in the lake bucket, each with the reasons. Fix the model or ask the source to send the data again, then rerun the failed days in Airflow.

A batch that fails before it is saved to S3 has no row in `ingestion_runs`. Look in Airflow for those.
