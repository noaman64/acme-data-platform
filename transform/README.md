# Transform

The dbt project, which turns raw tables into tested, documented tables for reporting.

- `models/staging/`: one view per raw table, with proper names and types. No business rules.
- `models/marts/`: the final tables that people use.
- `macros/`: pieces of SQL that several models share.

dbt has its own Python environment here, because its packages often clash with others.

## How to run

You need a MotherDuck token in `.env`. This builds every table and tests it:

```bash
make dbt-build ENV=dev
```

If a test fails, the tables that depend on it are not rebuilt, so bad data stops there.

## How to test

`make dbt-build` runs the data tests. To check the project without connecting to the warehouse:

```bash
make dbt-check
```
