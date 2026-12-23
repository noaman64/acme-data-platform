# Ingestion

Python package that collects data from each source, saves it unchanged to S3 and loads it into the warehouse. It does not depend on Airflow, so it can be run and tested on its own.

`src/acme_ingestion/core/` holds the code every source shares:

| File | What it does |
|---|---|
| `settings.py` | Reads settings, and stops if one is missing |
| `logs.py` | Writes logs as JSON |
| `windows.py` | Splits data into batches that never overlap |
| `web_client.py` | Calls web services, and tries again when they fail |
| `paging.py` | Reads long lists page by page, in the three usual ways |
| `sign_in.py` | Signs in to web services |
| `manifest.py` | Lists the files in a batch |
| `raw_writer.py` | Saves records to S3, then writes the manifest |
| `checking.py` | Checks each record, and says why any were rejected |

Three files watch over the platform, and Airflow runs them: `alerts.py` sends alerts, `freshness.py` checks that the final tables were updated on time, and `old_files.py` checks that S3 deletes old files.

`src/acme_ingestion/sources/` has one file per data source. `src/acme_ingestion/loaders/` copies saved files into the warehouse. There is one loader for MotherDuck and one for the Snowflake trial. `warehouse.py` opens the one that `ACME_WAREHOUSE` names, which is MotherDuck unless you change it.

`src/acme_ingestion/lambdas/` holds code that AWS Lambda runs. When a till file arrives in the lake's `inbox/` folder, `till_inbox.py` checks it and saves the good rows to `raw/`:

| What arrives | What happens |
|---|---|
| A good file | Its rows are saved, and loaded by `ingest_epos` the next morning |
| The same day again, under any name | It replaces the earlier file |
| A few bad rows | They go to `quarantine/` with the reasons, and the rest are saved |
| A file that is cut off, empty, or over 10% bad | Nothing is saved, and an alert is sent |

`raw_<env>.ops.ingestion_runs` has a row for every batch that was loaded or failed to load: rows collected, rejected and loaded, bytes, how long each part took, the code's git commit, and which columns arrived. The first time a source sends a column we have never seen, an alert is sent and loading carries on.

To add a source, follow [the runbook](../docs/runbooks/new-source.md).

## How to run

Collect exchange rates for one day into the environment named in `.env`. `END` is not included:

```bash
make extract SOURCE=frankfurter ENTITY=rates START=2026-10-01 END=2026-10-02
```

Then load it into the warehouse. Loading a day again replaces it:

```bash
make load SOURCE=frankfurter ENTITY=rates START=2026-10-01 END=2026-10-02
```

To load a whole raw table again from the files in S3, without asking the source:

```bash
make reload SOURCE=pms ENTITY=stays
```

To collect, load and build the dbt tables in one go:

```bash
make pipeline SOURCE=frankfurter ENTITY=rates START=2026-10-01 END=2026-10-02
```

To copy the front desk database's past, with the source databases running:

```bash
make copy-pms START=2024-02-01 END=2026-12-22
```

After that, Airflow copies each hour's changes.

To copy an outside company's past, with `make apis-up` running:

```bash
make copy-company SOURCE=workforce START=2024-12-23 END=2026-12-22
```

`SOURCE` can be `procurement`, `workforce` or `loyalty`. Each one is mostly a list of settings in `sources/companies.py`.

To collect the past weather at every hotel, from [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0):

```bash
make copy-weather START=2024-12-23 END=2026-12-22
```

## How to test

```bash
make test
make test-lambda
```

The tests use a pretend S3, pretend web services and a database in memory, so they never reach the real ones. `make test-lambda` packs the function and runs it in the same image that AWS uses.

`tests/integration/` runs the whole pipeline three times, including dbt, and checks that the result never changes. It takes about 10 seconds.
