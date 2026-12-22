# Warehouse

SQL scripts that set up the warehouse databases and schemas. They are written to be safe to run more than once.

Each environment has two databases: `raw_<env>` for data as it arrived, and `analytics_<env>` for the tables dbt builds. `analytics_ci` is for GitHub's temporary tables.

## How to run

You need the DuckDB command-line tool, and a MotherDuck token in `.env`. `ENV` can be dev, uat, prod or ci.

```bash
make warehouse-setup ENV=dev
```

## How to test

Run it twice. The second run should succeed and change nothing.
