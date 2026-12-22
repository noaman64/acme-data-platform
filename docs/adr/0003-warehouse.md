# ADR-0003: MotherDuck day to day, with Snowflake as a second warehouse

- **Status:** accepted
- **Date:** 2026-12-22

## Situation

The project needs a cloud warehouse that costs nothing for several months and that GitHub's automation can reach. It should also be shown to work on Snowflake, but a Snowflake trial lasts only 30 days.

## Decision

Use DuckDB hosted by MotherDuck for every environment. Later, run the same pipeline on a Snowflake trial.

To keep that move small:

- use dbt's cross-database macros, which produce the right SQL for each warehouse;
- keep any warehouse-specific SQL in macros with a version for each warehouse;
- put loading behind one shared interface.

## Alternatives considered

- **Snowflake only.** The trial would end long before the project does.
- **Postgres.** Strong access control, but designed for applications' day-to-day reads and writes, not analysis.
- **Databricks Free Edition.** Would not show that the platform runs on Snowflake.

## Consequences

- No warehouse cost, as long as usage stays within the free plan.
- MotherDuck has no access control like Snowflake's roles, so dev, uat and prod are kept apart by naming and care, not by enforced permissions.
- Snowflake features such as Snowpipe, streams and tasks can't be used until the trial.
- A local DuckDB file allows only one process to write at a time.
