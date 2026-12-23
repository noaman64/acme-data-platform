# Replace the MotherDuck token

The token lets our code read and change the warehouse. Replace it every 90 days, or straight away if it may have leaked.

It is kept in:

- `.env` on your computer, for commands you run yourself;
- AWS Parameter Store, one copy per environment, for Airflow;
- Power BI on your computer, if you use the report.

## If it may have leaked

Do step 5 first. Pipelines will fail until you finish the other steps, but nothing is lost.

## Steps

1. In MotherDuck's website, open **Settings**, then **Access Tokens**, and create a new token with an end date. Don't share your screen.
2. Put it in `.env`, in place of the old one, as `MOTHERDUCK_TOKEN`.
3. Sign in with `aws login`. For each environment you use, delete the old copy and save the new one. The script keeps any secret that is already there, so the old one must go first:

   ```bash
   aws ssm delete-parameter --name /acme-dp/dev/airflow/connections/acme_warehouse
   ./scripts/create_airflow_secrets.sh dev
   ```

   It should print `created` for `acme_warehouse` and `kept` for the rest. Airflow reads it from AWS when each step starts, so there is no need to restart it.
4. Check that it works. Start `ingest_frankfurter` by hand in Airflow, and see that its `load` step is green. For your own computer, run:

   ```bash
   make warehouse-setup ENV=dev
   ```

   It should print `dev is ready`.
5. In MotherDuck's website, delete the old token.
6. If you use the Power BI report, enter the new token as its password. See `bi/README.md`.
