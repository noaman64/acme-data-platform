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

## How to run

Nothing to run yet.

## How to test

```bash
make test
```

The tests use a pretend S3 and pretend web services, so they never reach the real ones.
