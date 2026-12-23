# Transform

The dbt project, which turns raw tables into tested, documented tables for reporting.

- `models/staging/`: one view per raw table, with proper names and types. No business rules.
- `models/intermediate/`: steps in between, such as splitting a stay into nights. Not for reports.
- `models/marts/`: the final tables that people use.
- `seeds/`: small lists that hardly ever change, such as what the front desk's codes mean.
- `snapshots/`: history that a source doesn't keep itself.
- `macros/`: pieces of SQL that several models share. SQL that differs between warehouses lives here.

Staging marks bad rows instead of dropping them, for example `has_known_package`. For the booking platform there are two models per table: the rows as they are now, and `_history` with every change.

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
