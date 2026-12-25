# Orchestration

Airflow, which schedules the pipelines and retries failures. The data collection logic lives in `ingestion/` and the SQL models live in `transform/`.

## How to run

You need Docker, `aws` and the profiles in `~/.aws-acme-airflow`. Build the image once, and again whenever the code changes:

```bash
make airflow-image
make up ENV=dev
```

Then open <http://localhost:8080> and sign in as `admin`. This prints the password:

```bash
aws ssm get-parameter --with-decryption --name /acme-dp/dev/airflow/internal/admin_password --query Parameter.Value --output text
```

`make down ENV=dev` stops it and keeps its history.

### Other environments

| Environment | Address |
|---|---|
| dev | <http://localhost:8080> |
| uat | <http://localhost:8081> |
| prod | <http://localhost:8082> |

Each one is a separate copy with its own history, login, AWS role and databases. Before the first start, create its secrets:

```bash
./scripts/create_airflow_secrets.sh uat
```

Then use the same commands with `ENV=uat` or `ENV=prod`. Run one at a time on a laptop, because each copy needs about 3 GB of memory. New copies start with every pipeline paused.

dev reads the pipeline files from your folder. uat and prod only use what is in the image, so build it from an up-to-date `main`.

Secrets are kept encrypted in AWS Parameter Store under `/acme-dp/<env>/airflow/`, never in files here.

## Pipelines

| Pipeline | What it does |
|---|---|
| `ingest_frankfurter` | Every day, collects the exchange rates, loads them and checks them |
| `ingest_pms` | Every hour, copies the guests, stays and bills that changed at the front desk |
| `reconcile_pms` | Every Monday, lists every ID at the front desk to find rows that were deleted |
| `ingest_booking_cdc` | Every hour, loads the inserts, updates and deletes made on the booking platform |
| `ingest_epos` | Every day, waits for every hotel's till file, then loads all the files that have arrived, however late they are |
| `ingest_open_meteo` | Every day, collects the weather at each hotel, one step per hotel. Weather data by [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0 |
| `ingest_procurement`, `ingest_workforce`, `ingest_loyalty` | Every day, copy data from the three outside companies' web services |
| `transform_dbt` | When the till files, the last data of the day, have arrived, builds and tests the dbt tables and records guest history, one step per table. Tests that compare tables with each other run once all are built |
| `check_freshness_targets` | Every morning, checks that each final table was updated on time, and saves the results |
| `clean_up` | Every Sunday, deletes Airflow's records of runs over 90 days old, and checks that S3 is deleting old files |

Pipeline files only say what runs, when and in what order. The work itself is in `ingestion/` and `transform/`.

After adding a dbt model, run `make airflow-image` and `make up ENV=dev` again: the list of models is worked out when the image is built.

## Alerts

| Alert | How serious | When it is sent |
|---|---|---|
| A step failed | Error | It has used up all its tries |
| Tables not updated on time | Error | At 08:05 UTC, one alert for all of them |
| A run is late | Warning | A daily or weekly pipeline takes over 6 hours, or another one over 1 hour |
| New column in a source | Warning | A source sends a column we have not seen before |
| Old files not deleted | Warning | On Sundays, if S3 still holds files past their limit |

An error means that data is missing or wrong, so look today. A warning can wait. Every alert names its owner and links to a [runbook](../docs/runbooks/README.md) that says what to do.

In uat and prod, alerts go to the environment's AWS topic, `acme-dp-<env>-alerts`. Nobody is subscribed to it yet. In dev they are only written to the logs: a failure is in the step's own log, and a late run is in `logs/executor_callbacks/`.

The late alert only covers runs that exist. `check_freshness_targets` notices if `transform_dbt` never started. If Airflow itself is off, nothing is sent. Airflow still calls deadline alerts experimental, so check them after an upgrade.

## Is the data on time?

Each final table must be updated by 08:00 UTC. The target is `update_by_utc` in `transform/dbt_project.yml`, and a table can set its own under `meta` in its `.yml` file. After changing one, build the image again.

The check reads the records that dbt leaves in S3, so it rebuilds nothing. Each day's results go to `raw_<env>.ops.slo_daily`, one row per table:

```sql
select day, table_name, is_met, minutes_late, reason from raw_dev.ops.slo_daily order by day desc, table_name;
```

## Logs

When a step ends, its log moves to the environment's artifacts bucket, under `airflow-logs/`. The website reads it from there, so nothing changes when you open a log. If S3 can't be reached, the log stays on this computer.

Airflow replaces saved logins with `***` before it writes a log, so they are hidden in S3 too. It can only hide what it knows is secret, so read logins with `Connection.get`, never from a file.

## The front desk database

`ingest_pms` reads each hour's changes using `updated_at`, plus the 15 minutes before, to catch rows that were saved late. So the raw tables can hold a row more than once, and dbt keeps the newest.

It starts from 22 December 2026. Load anything older with `make copy-pms`, which goes a month at a time.

Running an old hour again is safe, but it only finds rows that have not changed since. Newer versions are in later hours.

In a new environment, run `ingest_pms` and `reconcile_pms` once before `transform_dbt`, because dbt needs their tables to exist.

## The booking platform

`ingest_booking_cdc` reads changes that Debezium has already recorded, so `make cdc-up` must be running. See `services/cdc/`.

It saves the place it has read up to last, after checking the load. If a step fails, the next run reads the same changes again and replaces them.

## How to test

This checks every pipeline file inside the real image:

```bash
make test-dags
```

`docker compose -p acme-dev ps` should show every running part as healthy.
