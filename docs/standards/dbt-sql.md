# dbt and SQL standards

How we write dbt models here, and why. `make lint-sql` checks the layout of the SQL, and `make dbt-review` checks the shape of the project against dbt's own advice. Both run on every pull request.

## Folders and names

| Folder | Name | What belongs there | Saved as |
|---|---|---|---|
| `models/staging/<source>/` | `stg_<source>__<table>` | One model per raw table: rename, set types, convert times to UTC. No joins to other sources. | view |
| `models/intermediate/<subject>/` | `int_<subject>__<what it does>` | Steps that several tables need. Not for reports. | view, or a table if it is slow |
| `models/marts/<area>/` | `fct_`, `dim_` or `mart_` | The tables that reports use. | table |

- `fct_` tables hold things that happened, such as a booking. `dim_` tables describe things, such as a hotel. A `mart_` table is ready for one use.
- Say what one row is in the first line of every description.
- Name columns the same way everywhere: `_id` or `_no` for IDs, `_key` for IDs that the warehouse makes, `_at` for times in UTC, `_on` or `_date` for dates, `_amount` for money in pounds, and `is_` or `has_` for true or false.

## SQL

- Lower case, commas at the end of the line, 100 characters at most.
- Begin with the tables you read, each in its own `with` block, then one block per step.
- Give every table a full name (`bookings`, not `b`), and say which table a column comes from when there is a join.
- Write `on` rather than `using`, so it is clear which table each column belongs to.
- Comment on why, not on what the SQL already says.
- Put anything that differs between DuckDB and Snowflake, such as reading JSON, in a macro in `macros/`.

## Getting the numbers right

- **Dates:** use the hotel's business date or trading day from the source. Never work it out from a UTC time, because a drink sold at 00:30 belongs to the evening before.
- **Money:** use `decimal`, never `float`. The `money` macro does this.
- **History:** to find how something was at the time, use `happened_at >= valid_from and (happened_at < valid_to or valid_to is null)`. Using `between` would match two versions at the moment of a change.
- **Joins:** a join must not add rows by accident. Test that the ID is unique in every table.
- **Bad rows:** mark them in staging rather than dropping them, so somebody can see and fix them.
- **Incremental models:** look back a few days for late changes, and explain when to rebuild from the start.
- **Matching guests:** when unsure, keep two records apart. Joining two people would show one of them the other's details.

## Tests

- Every model has a `unique` and `not_null` test on its ID, or on the columns that together make a row unique.
- List the other columns that must always be filled under the `never_empty` test. It checks them all with one query, where a `not_null` test on each would need one query per column, and MotherDuck charges at least a second for each.
- Every table in `marts/` has a contract, which fixes its columns and types.
- Tricky logic has a unit test with a few made-up rows. Include the case that must not match.
- Totals that must agree have a test in `tests/`, for example that profit and loss adds up to the facts.
- Links between tables only warn, because some rows arrive late.

## Personal details

- Mark the column with `contains_pii: true`.
- Pass it through the `hide_personal` macro in any table for reports, so it is only readable in prod.

## When we don't follow the advice

Add a line to `transform/seeds/dbt_project_evaluator_exceptions.csv` with the reason. Without one, `make dbt-review` fails.
