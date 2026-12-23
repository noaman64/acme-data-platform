"""Copy dev's raw tables to a file on this computer.

dbt can then be run and tested here as often as you like. MotherDuck's free plan only allows
a little computing each day, and full builds soon use it up.
"""

import os
import sys
from pathlib import Path

import duckdb


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    unfinished = folder / "raw_copying.duckdb"
    unfinished.unlink(missing_ok=True)
    token = os.environ["MOTHERDUCK_TOKEN"]
    with duckdb.connect("md:raw_dev", config={"motherduck_token": token}) as connection:
        connection.execute(f"ATTACH '{unfinished}' AS copy")
        tables = connection.execute(
            """SELECT schema_name, table_name FROM duckdb_tables()
            WHERE database_name = 'raw_dev' ORDER BY ALL"""
        ).fetchall()
        for schema, table in tables:
            connection.execute(f"CREATE SCHEMA IF NOT EXISTS copy.{schema}")
            connection.execute(
                f"CREATE TABLE copy.{schema}.{table} AS FROM raw_dev.{schema}.{table}"
            )
            print(f"copied {schema}.{table}", flush=True)
        # Closes the file, so that every row is in it before it is renamed.
        connection.execute("DETACH copy")
    # Only replace the last copy once this one is complete.
    unfinished.replace(folder / "raw_local.duckdb")


if __name__ == "__main__":
    main()
