# A pipeline step failed

A step has used up all its tries. The steps after it did not run, so the tables keep their last good data.

## Find the cause

1. Open the **Log** link in the alert, on the computer that runs Airflow. Read upwards from the end to the first error.
2. If Airflow is off, read the log from S3:

   ```bash
   bucket=$(aws ssm get-parameter --name /acme-dp/dev/config/artifacts_bucket --query Parameter.Value --output text)
   aws s3 ls "s3://$bucket/airflow-logs/dag_id=ingest_pms/" --recursive | tail
   aws s3 cp "s3://$bucket/THE_FILE_YOU_FOUND" -
   ```

3. Find the error here:

| What the log says | What to do |
|---|---|
| `You've reached the daily compute limit for this plan`, or a step ran out of time while saving a small table | [MotherDuck's daily limit is used up](motherduck-daily-limit.md) |
| `Debezium has been silent` or `LostChangesError` | [Booking changes are behind](booking-changes-behind.md) |
| A web service did not answer | Wait until it works again. For the pretend companies, check with `docker ps` that `acme-sources-mock-apis-1` is running, and start it with `make apis-up` |
| The front desk database can't be reached | Start it with `make sources-up` |
| `not permitted to log in`, or `password authentication failed` | The source no longer accepts our login. Ask its owner whether the user was switched off or its password changed. A new password goes in AWS, under `/acme-dp/dev/airflow/connections/` |
| `columns but ... values were supplied` | A table has columns that the running code doesn't know. Move Airflow to the newer version |
| Too many records were rejected | Look at them in `quarantine/` in the lake bucket. Each one has its reasons, and they are kept for 30 days |
| `No till file for ... yet from`, and `wait_for_every_hotel` failed | A hotel has not sent its till file, or the file was refused. Look for it in `quarantine/epos/` in the lake bucket, and ask the hotel to send it again. The next run loads it, however late it is |
| `till_bills_are_never_negative` failed | The tills sent bad bills. Ask the hotel to send that day's file again, corrected |
| A dbt test failed | The log names the test. Find the bad rows, then fix the model or the source |
| MotherDuck refused the token | [Replace the MotherDuck token](replace-motherduck-token.md) |
| AWS refused the login | [Replace the Airflow access key](replace-airflow-key.md) |

## Put it right

Fix the cause first. Then open the run in Airflow, choose the failed step and press **Clear**, with **Downstream** switched on. That step and the ones after it run again. This is safe, because each load replaces its own earlier rows.

If many runs failed for the same reason, see [Collect past days again](backfill-source.md).

## Check

- The run is green in Airflow.
- The load is recorded in the warehouse:

  ```sql
  select source, entity, status, rows_loaded, recorded_at
  from raw_dev.ops.ingestion_runs
  order by recorded_at desc
  limit 10;
  ```
