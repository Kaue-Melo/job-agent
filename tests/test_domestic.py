import pytest

from agent.eligibility import FOREIGN_PREFIX, EligibilityChecker
from agent.main import load_config
from agent.models import Job, compile_any

CFG = load_config()
ALERT_LOC = compile_any(CFG["domestic"]["alert_location"])
PAY = compile_any(CFG["domestic"]["pay"])


@pytest.mark.parametrize("location, domestic", [
    ("São Paulo, São Paulo, Brazil", True),
    ("Brazil (Remote)", True),
    ("Joinville, Santa Catarina, Brasil", True),
    ("América Latina", False),
    ("Latin America (Remote)", False),
    ("Alemanha", False),
])
def test_local_de_alerta_no_brasil_e_vaga_nacional(location, domestic):
    assert bool(ALERT_LOC.search(location)) is domestic


def test_pagamento_em_real_e_vaga_nacional():
    assert PAY.search("Salário: R$ 6.000 + benefícios, regime CLT")
    assert not PAY.search("USD 3,000/month, contractor via Deel")


def test_alerta_com_local_estrangeiro_vai_para_revisao():
    checker = EligibilityChecker(CFG["eligibility"])
    job = Job(title="Data Analyst", company="X", url="u", description="", location="Alemanha",
              title_only=True)
    result = checker.check(job)
    assert result.status == "revisar" and result.reason.startswith(FOREIGN_PREFIX)
    job.title_only = False   # com descrição completa, o local restrito continua eliminatório
    assert checker.check(job).status == "inelegivel"
