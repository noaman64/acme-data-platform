"""Remove the tables that a pull request's checks made: python scripts/drop_pr_schemas.py 12"""

import os
import re
import sys

import duckdb


def find_schemas(connection: duckdb.DuckDBPyConnection, database: str, number: int) -> list[str]:
    """The underscore after the number matters: pull request 1 must not match pr_12_marts."""
    rows = connection.execute(
        "SELECT schema_name FROM duckdb_schemas() WHERE database_name = ? ORDER BY 1", [database]
    ).fetchall()
    return [name for (name,) in rows if re.fullmatch(rf"pr_{number}(_[a-z_]+)?", name)]


def main() -> None:
    number = int(sys.argv[1])
    # Only ever the database for checks, which holds nothing that anybody needs.
    database = "analytics_ci"
    token = os.environ["MOTHERDUCK_TOKEN"]
    with duckdb.connect(f"md:{database}", config={"motherduck_token": token}) as connection:
        for schema in find_schemas(connection, database, number):
            connection.execute(f'DROP SCHEMA "{database}"."{schema}" CASCADE')
            print(f"removed {schema}")


if __name__ == "__main__":
    main()
