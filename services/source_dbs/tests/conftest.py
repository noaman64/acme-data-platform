import os
from typing import Any

import psycopg


def connect(database: str, login: str) -> psycopg.Connection[Any]:
    """Connect to the temporary copy that "make test-sources" starts."""
    name = "ADMIN" if login == "postgres" else login.upper()
    return psycopg.connect(
        host="127.0.0.1",
        port=os.environ["SOURCE_DBS_PORT"],
        dbname=database,
        user=login,
        password=os.environ[f"{name}_PASSWORD"],
        autocommit=True,
    )
