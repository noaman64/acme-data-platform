"""Signs in to Snowflake as one environment's loader."""

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from snowflake.connector import SnowflakeConnection


class Cursor(Protocol):
    """The part of a Snowflake cursor that we use, so that tests can pretend to be one."""

    def execute(self, command: str, params: Sequence[Any] | None = None, /) -> Any: ...
    def fetchone(self) -> Any: ...
    def fetchall(self) -> Any: ...


class Connection(Protocol):
    def cursor(self) -> Cursor: ...


class SnowflakeSettings(BaseSettings):
    """Read from SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER and SNOWFLAKE_PRIVATE_KEY."""

    model_config = SettingsConfigDict(
        env_prefix="SNOWFLAKE_", env_file=".env", extra="ignore", env_ignore_empty=True
    )

    account: str
    user: str
    # The key itself. It may be on one line, without its first and last lines.
    private_key: SecretStr


def connect(env: str) -> "SnowflakeConnection":
    """Open a connection that can only change one environment's raw data."""
    # Imported here because only Snowflake needs it: it is not installed for MotherDuck.
    import snowflake.connector

    settings = SnowflakeSettings()
    return snowflake.connector.connect(
        account=settings.account,
        user=settings.user,
        authenticator="SNOWFLAKE_JWT",
        private_key=key_text(settings.private_key.get_secret_value()),
        role=f"LOADER_{env.upper()}",
        warehouse=f"LOADING_WH_{env.upper()}",
        database=f"RAW_{env.upper()}",
        autocommit=True,
        session_parameters={
            # A time without a zone is taken to be in the session's zone.
            "TIMEZONE": "UTC",
            # A label on every query, so we can see what loading costs.
            "QUERY_TAG": json.dumps({"app": "ingestion", "env": env}),
        },
    )


def key_text(key: str) -> str:
    """The key on one line, without the BEGIN and END lines, which is what Snowflake wants."""
    return "".join(line.strip() for line in key.splitlines() if not line.startswith("-----"))
