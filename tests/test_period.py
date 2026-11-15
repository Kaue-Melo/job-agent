from datetime import datetime

from agent.main import load_config, run_period

TURNOS = load_config()["run"]["turnos"]


def test_turno_informado_pelo_disparo(monkeypatch):
    monkeypatch.setenv("RUN_PERIOD", "tarde")
    assert run_period(datetime(2026, 1, 1, 8, 5), TURNOS) == "tarde"


def test_auto_usa_ultimo_turno_que_ja_passou(monkeypatch):
    monkeypatch.setenv("RUN_PERIOD", "auto")
    assert run_period(datetime(2026, 1, 1, 9, 0), TURNOS) == "manhã"
    assert run_period(datetime(2026, 1, 1, 20, 0), TURNOS) == "tarde"
    assert run_period(datetime(2026, 1, 1, 3, 0), TURNOS) == "tarde"
