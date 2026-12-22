import io
import json
import logging

import pytest
from acme_ingestion.core.logs import set_up_logging
from acme_ingestion.core.settings import Settings
from pydantic import ValidationError


def test_missing_environment_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACME_ENV", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_unknown_environment_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACME_ENV", "production")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_token_is_hidden_when_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACME_ENV", "dev")
    monkeypatch.setenv("MOTHERDUCK_TOKEN", "very-secret")
    assert "very-secret" not in repr(Settings(_env_file=None))


def test_logs_are_json_with_extra_fields() -> None:
    stream = io.StringIO()
    set_up_logging(stream=stream)
    logging.getLogger("acme_ingestion.test").info("done", extra={"rows": 5})
    entry = json.loads(stream.getvalue())
    assert (entry["message"], entry["rows"], entry["level"]) == ("done", 5, "INFO")
