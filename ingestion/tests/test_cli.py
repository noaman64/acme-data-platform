from datetime import date

import pytest
from acme_ingestion import cli


@pytest.mark.parametrize("command", ["extract", "load"])
def test_passes_the_options_on(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(cli, command, lambda *options: calls.append(options))
    options = f"{command} --source frankfurter --entity rates --start 2026-10-01 --end 2026-10-02"
    assert cli.main(options.split()) == 0
    assert calls == [("frankfurter", "rates", date(2026, 10, 1), date(2026, 10, 2))]


def test_a_failure_gives_a_failing_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(cli, "extract", fail)
    options = "extract --source frankfurter --entity rates --start 2026-10-01 --end 2026-10-02"
    assert cli.main(options.split()) == 1


def test_unknown_source_is_refused() -> None:
    options = "extract --source nope --entity rates --start 2026-10-01 --end 2026-10-02"
    with pytest.raises(SystemExit):
        cli.main(options.split())


def test_reload_passes_the_options_on(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(cli, "reload", lambda *options: calls.append(options))
    assert cli.main("reload --source pms --entity stays".split()) == 0
    assert calls == [("pms", "stays")]
