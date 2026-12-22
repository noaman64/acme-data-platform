from importlib.metadata import version


def test_version() -> None:
    assert version("acme-ingestion") == "0.1.0"
