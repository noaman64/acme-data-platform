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

Secrets are kept encrypted in AWS Parameter Store under `/acme-dp/<env>/airflow/`, never in files here.

## Pipelines

| Pipeline | What it does |
|---|---|
| `ingest_frankfurter` | Every day, collects the exchange rates, loads them and checks them |
| `transform_dbt` | Whenever new rates arrive, builds and tests the dbt tables, one step per table |

Pipeline files only say what runs, when and in what order. The work itself is in `ingestion/` and `transform/`.

After adding a dbt model, run `make airflow-image` and `make up ENV=dev` again: the list of models is worked out when the image is built.

## How to test

This checks every pipeline file inside the real image:

```bash
make test-dags
```

`docker compose -p acme-dev ps` should show every running part as healthy.
