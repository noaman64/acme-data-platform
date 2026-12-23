# Snowflake trial plan

What to do on each day of the 30-day Snowflake trial. The clock starts at sign-up and can't be paused, so everything that can be done without an account is done first.

The trial ends after 30 days, or when the $400 of free use runs out.

## Before you sign up

- [x] Terraform code for the account: `infra/snowflake/`.
- [x] SQL for the raw tables, and a program that runs it: `warehouse/snowflake/`.
- [x] A loader for Snowflake, and dbt settings for it.
- [ ] Make a key pair for Terraform and one for each environment's Airflow. Keep the private keys in AWS Parameter Store as secure strings.
- [x] Make the warehouse a setting in Airflow: `ACME_WAREHOUSE` in `orchestration/envs/`. Only `make copy-truth` still writes straight to MotherDuck.
- [ ] Check that the raw files are still in S3. Dev's are deleted after 30 days.
- [ ] Pick 30 days in which you have time in the first two weeks, and when showing the result is useful.

## Day 1: sign up, and set the limits

Choose carefully, because these can't be changed later:

| Question | Answer | Why |
|---|---|---|
| Cloud | AWS | Our files are in S3 |
| Region | London, `eu-west-2` | The same as the files, so moving them is free and quick |
| Edition | Enterprise | Hiding personal details with masking policies needs it |

1. Turn on MFA for your own login.
2. Turn on emails about spending limits in your profile on Snowflake's website. They are off at first.
3. Work out how many credits $400 buys at the price shown for London. Set `account_credits` to about two thirds of that. The limits don't cover storage or Snowpipe, so those need the rest.
4. Run `infra/snowflake/first_login.sql`.
5. Follow [infra/snowflake](../infra/snowflake/README.md) to preview and apply. Terraform makes the spending limits before anything that uses credits.

**Check before going on:** `SHOW RESOURCE MONITORS` lists eight limits, and the one for the account has the level `ACCOUNT`. `SHOW WAREHOUSES` shows every warehouse as X-Small and suspended. `SHOW PARAMETERS LIKE 'TIMEZONE' IN ACCOUNT` says UTC. A second `terraform plan` finds nothing to change.

## Day 2: raw tables

For dev, then uat, then prod, with that Airflow user's login in `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and `SNOWFLAKE_PRIVATE_KEY`:

```bash
make snowflake-migrate ENV=dev
```

**Check:** `LIST @raw_dev.ops.lake` shows files. If it says access is denied, look at the AWS role's trust rule: it must have the same external ID as `DESCRIBE INTEGRATION s3_lake_dev`. Running the migrations again should apply none.

## Days 2 to 4: load and build

1. Load one small day of exchange rates in dev. These are the parts that a pretend Snowflake could not test, so check them first:
   - Rows arrive at all. If none do, compare `METADATA$FILENAME` with the file names in the manifest.
   - Loading the same day again leaves the same number of rows.
   - A load that fails half way leaves the earlier rows.
2. Load one hour of the front desk's data. Its files are Parquet, so check that times and money are exact.
3. Load the rest of dev, then build:

   ```bash
   cd transform
   uv run --group snowflake dbt build --profiles-dir snowflake --target dev
   ```

4. Fix differences in SQL in `transform/macros/` only. Run `make dbt-local` after each fix, to make sure that DuckDB still works.
5. Compare the number of rows and the total profit with MotherDuck. They must match.
6. Do the same in uat, then prod. Then let Airflow run each one for a day:
   - Save the Airflow user's private key as the password of a connection called `acme_snowflake`, in `/acme-dp/<env>/airflow/connections/`.
   - Set `ACME_WAREHOUSE=snowflake`, `SNOWFLAKE_ACCOUNT` and `SNOWFLAKE_USER` in `orchestration/envs/<env>.env`, then run `make up`. Remove them to go back to MotherDuck.

**Stop and think** if dev has used more than 15 credits by the end of day 4.

## Days 4 to 7: Snowpipe for till files

Snowpipe loads files as soon as they arrive, instead of once a morning.

1. Set it up for `raw/epos/` in dev only, as a new migration.
2. It loads files, not batches, so a day that is sent twice arrives twice. Remove the older copy in dbt.
3. Compare it with loading from Airflow: delay, cost, how you find out about a failure, and the order of loading.

Snowpipe is not covered by the spending limits. Look at its cost each day.

## Days 7 to 9: a table that keeps itself up to date

1. Build one dynamic table: money from future bookings, for each hotel.
2. Compare how fresh it is, and what it costs, with an incremental model that runs on a schedule.
3. **Suspend it the same day.** Each refresh starts a warehouse, so it uses credits even when nobody is looking.

## Days 9 to 16: things to show

- [ ] Copy prod to uat with a zero-copy clone, then hide the personal details. Replacing a database removes the permissions on it, so apply Terraform again afterwards.
- [ ] Drop a table in dev and bring it back with Time Travel.
- [ ] Hide email addresses with a masking policy, and check what `REPORTER_PROD` sees.
- [ ] Add up the cost of each dbt model. Every query has a label (`QUERY_TAG`) with its environment and model.
- [ ] Find the slowest model, and read its query profile to see where the time goes.
- [ ] Point the Power BI report at Snowflake, with the `REPORTER_PROD` role.

Take a screenshot as you finish each one.

## Days 17 to 25: write it up

- [ ] Screenshots of the roles, a query profile and the cost of each model.
- [ ] A recording of 3 to 5 minutes.
- [ ] `docs/snowflake-rehearsal.md`: what worked, what didn't, what it cost, and how it compares with MotherDuck.

Finish by day 25. After day 30 you can sign in, but not run a query.

## Days 26 to 30: finish

- [ ] Point every setting back at MotherDuck, and check that Airflow runs. Keep the Snowflake code.
- [ ] Save anything you still need, such as query history.
- [ ] Run `terraform destroy` in `infra/snowflake`, which also removes the AWS roles that let Snowflake in.
- [ ] Don't add a payment card, and the trial ends without a bill.

## Every day

It takes two minutes:

- Look at the credits used: `SHOW RESOURCE MONITORS`.
- Check that no warehouse is running without a reason: `SHOW WAREHOUSES`.
- Look at Snowpipe and storage, which the limits don't cover, on the cost page of Snowflake's website.
