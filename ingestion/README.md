# Ingestion

Python package that collects data from each source, saves it unchanged to S3 and loads it into the warehouse. It does not depend on Airflow, so it can be run and tested on its own.

`src/acme_ingestion/core/` holds the code every source shares:

| File | What it does |
|---|---|
| `settings.py` | Reads settings, and stops if one is missing |
| `logs.py` | Writes logs as JSON |
| `windows.py` | Splits a date range into days that never overlap |
| `web_client.py` | Calls web services, and tries again when they fail |
| `manifest.py` | Lists the files in a batch |
| `raw_writer.py` | Saves records to S3, then writes the manifest |
| `checking.py` | Checks each record, and says why any were rejected |

`src/acme_ingestion/sources/` has one file per data source. `src/acme_ingestion/loaders/` copies saved files into the warehouse.

## How to run

Collect exchange rates for one day into the environment named in `.env`. `END` is not included:

```bash
make extract SOURCE=frankfurter ENTITY=rates START=2026-10-01 END=2026-10-02
```

Then load it into the warehouse. Loading a day again replaces it:

```bash
make load SOURCE=frankfurter ENTITY=rates START=2026-10-01 END=2026-10-02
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

## How to test

```bash
make test
```

The tests use a pretend S3, pretend web services and a database in memory, so they never reach the real ones.

`tests/integration/` runs the whole pipeline three times, including dbt, and checks that the result never changes. It takes about 10 seconds.
