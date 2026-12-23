# Warehouse

SQL scripts that set up the warehouse databases and schemas. They are written to be safe to run more than once.

Each environment has two databases: `raw_<env>` for data as it arrived, and `analytics_<env>` for the tables dbt builds. `analytics_ci` is for GitHub's temporary tables.

- `bootstrap/`: MotherDuck, which we use day to day.
- `snowflake/migrations/`: Snowflake, for the trial. Terraform makes the databases ([infra/snowflake](../infra/snowflake/README.md)), and these files make what is inside the raw one.

## How to run

You need the DuckDB command-line tool, and a MotherDuck token in `.env`. `ENV` can be dev, uat, prod or ci.

```bash
make warehouse-setup ENV=dev
```

For Snowflake, set `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and `SNOWFLAKE_PRIVATE_KEY` for that environment's Airflow user, and sign in to AWS:

```bash
make snowflake-migrate ENV=dev
```

This runs the files in number order, and writes down which ones have run in `ops.migrations`. To change something later, add a new file. A file that has already run can't be edited, because environments would then differ without anyone noticing.

## How to test

Run it twice. The second run should succeed and change nothing.

`make test` runs the Snowflake files against a pretend Snowflake.
