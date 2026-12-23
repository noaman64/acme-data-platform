# Transform

The dbt project, which turns raw tables into tested, documented tables for reporting.

- `models/staging/`: one view per raw table, with proper names and types. No business rules.
- `models/intermediate/`: steps in between, such as splitting a stay into nights. Not for reports.
- `models/marts/`: the final tables that people use.
- `models/semantic/`: one shared definition of each measure, such as RevPAR.
- `seeds/`: small lists that hardly ever change, such as what the front desk's codes mean.
- `snapshots/`: history that a source doesn't keep itself.
- `macros/`: pieces of SQL that several models share. SQL that differs between warehouses lives here.

Staging marks bad rows instead of dropping them, for example `has_known_package`. For the booking platform there are two models per table: the rows as they are now, and `_history` with every change.

## The final tables

| Table | One row per |
|---|---|
| `fct_daily_hotel_pnl` | hotel per day: sales, costs, occupancy and weather |
| `fct_room_nights` | occupied room per night |
| `fct_bookings` | online booking |
| `fct_epos_checks`, `fct_epos_check_lines` | restaurant or bar bill, and line on it |
| `fct_shifts` | shift that is over |
| `fct_invoice_lines` | line on a supplier's invoice |
| `mart_guest_profiles` | guest |
| `mart_lapsed_guests` | guest to invite back, sent to S3 every Monday |
| `dim_guests` | guest, for each time they moved. Facts point to the guest as they were at the time |

Their columns and types are fixed by contracts, so a change that would break a report fails here first. Guests' and employees' personal details are readable only in prod. Elsewhere they are replaced by codes.

Each one must be updated by 08:00 UTC every day. `update_by_utc` in `dbt_project.yml` sets this, and Airflow checks it every morning.

`fct_bookings` and `fct_epos_check_lines` only process rows loaded in the last few days. After changing how they work, rebuild them from the start with `dbt build --full-refresh --select <name>`.

dbt has its own Python environment here, because its packages often clash with others.

## How to run

You need a MotherDuck token in `.env`. This builds every table and tests it:

```bash
make dbt-build ENV=dev
```

If a test fails, the tables that depend on it are not rebuilt, so bad data stops there.

To make a website that describes every table, and shows where its data comes from and who uses it:

```bash
make dbt-docs
```

The version on `main` is published at <https://noaman64.github.io/acme-data-platform/>.

To ask for a measure by name:

```bash
make metrics METRICS=revpar,occupancy_percent BY=hotel__region
```

## Snowflake

The same project also builds on Snowflake, for the trial. Its settings are in `snowflake/profiles.yml`, and its adapter is an optional group of packages, so MotherDuck doesn't need it:

```bash
uv run --group snowflake dbt build --profiles-dir snowflake --target dev
```

SQL that differs has a `duckdb__` and a `snowflake__` version of its macro in `macros/`.

## How to test

While you work, use a copy of dev's raw data on your own computer. It is free and quicker than MotherDuck, whose free plan only allows a little computing a day:

```bash
make copy-raw                      # once, or when you want newer data
make dbt-local                     # build and test everything
make dbt-local ONLY=fct_bookings+  # one table and what depends on it
```

To check the project without any data:

```bash
make dbt-check
make dbt-check-snowflake
```

To check the style of the SQL, and the project against dbt's own advice:

```bash
make lint-sql
make dbt-review
```

`make fix-sql` puts most style problems right. The rules are in [the standards](../docs/standards/dbt-sql.md).

On GitHub, a pull request builds and tests only the models it changes and those that depend on them. They go into their own schemas, such as `pr_12_marts` in `analytics_ci`, and everything else is read from dev. The schemas are removed when the pull request closes.

One known gap: these checks should only be able to write to `analytics_ci`, but MotherDuck's token can write anywhere. In Snowflake, a separate role for the checks closes this gap.
