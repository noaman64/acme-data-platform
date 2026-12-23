"""Logins that Airflow looks up in AWS. Only pipelines use this, because it needs Airflow."""

import os


def warehouse_secret() -> str:
    """What the warehouse in use asks for: see warehouse.py."""
    from airflow.sdk import Connection  # type: ignore[import-not-found]

    name = "acme_snowflake" if os.environ.get("ACME_WAREHOUSE") == "snowflake" else "acme_warehouse"
    secret = Connection.get(name).password
    if not secret:
        raise ValueError(f"The {name} connection has no password")
    return str(secret)
