"""Settings, read from environment variables or the .env file."""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Creating this fails straight away if a required setting is missing or wrong."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    acme_env: Literal["dev", "uat", "prod"]
    aws_region: str = "eu-west-2"
    # Which warehouse to use. See warehouse.py.
    acme_warehouse: Literal["motherduck", "snowflake"] = "motherduck"
    # SecretStr hides the value if the settings are ever printed. Only loading needs it.
    motherduck_token: SecretStr | None = None
    # Where to find the booking platform's changes.
    kafka_servers: str = "redpanda:9092"
    # Only used when copying the front desk database from this computer, not from Airflow.
    pms_reader_password: SecretStr | None = None
    truth_reader_password: SecretStr | None = None
    # The same, for the outside companies.
    procurement_api_key: SecretStr | None = None
    workforce_client_secret: SecretStr | None = None
    loyalty_api_key: SecretStr | None = None
