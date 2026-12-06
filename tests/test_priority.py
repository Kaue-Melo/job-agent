from datetime import date
from pathlib import Path

import pytest
import yaml

from agent.main import PRIORITY
from agent.models import Job
from agent.notify import build_email
from agent.priority import Prioritizer
from agent.scoring import Scorer

CFG = yaml.safe_load((Path(__file__).parents[1] / "config.yaml").read_text(encoding="utf-8"))

BASE = """What you'll do
Build Power BI dashboards and SQL models for stakeholders. Track KPIs and maintain ETL pipelines.
Requirements
3+ years of experience with Power BI, DAX and SQL."""


@pytest.fixture
def prioritizer():
    return Prioritizer(CFG["priority"])


def job(description=BASE, company="Acme", location="Worldwide", title="BI Analyst"):
    return Job(title=title, company=company, url=f"https://x/{company}", description=description,
               location=location)


def test_vaga_sem_sinal_nao_tem_bonus(prioritizer):
    res = prioritizer.evaluate(job())
    assert res.bonus == 0 and res.tags == []


def test_empresa_de_talentos_latam(prioritizer):
    res = prioritizer.evaluate(job(company="BairesDev"))
    assert "Empresa de talentos LATAM" in res.tags


def test_latam_pela_localizacao(prioritizer):
    assert "Aberta a LATAM" in prioritizer.evaluate(job(location="LATAM")).tags


def test_contractor_e_fuso(prioritizer):
    desc = BASE + "\nThis is an independent contractor role paid via Deel. Must work EST business hours."
    tags = prioritizer.evaluate(job(desc)).tags
    assert "Contractor/EOR" in tags and "Fuso das Américas" in tags


def test_bonus_tem_teto(prioritizer):
    desc = BASE + "\nContractor role for LATAM talent, overlap with US time zones."
    res = prioritizer.evaluate(job(desc, company="Revelo", location="Latin America"))
    assert res.bonus == CFG["priority"]["max_bonus"]


def test_bonus_nao_altera_o_score():
    scorer = Scorer(CFG, today=date(2026, 12, 5))
    plain = scorer.evaluate(job())
    boosted = scorer.evaluate(job(company="Strider"))
    assert plain.score == boosted.score
    assert boosted.priority_bonus > 0 and boosted.rank_score > boosted.score


def test_vaga_latam_sobe_na_selecao_dentro_da_mesma_classificacao():
    scorer = Scorer(CFG, today=date(2026, 12, 5))
    evs = [scorer.evaluate(job(company="Global Co")),
           scorer.evaluate(job(BASE + "\nIndependent contractor role.", company="Nearshore Co",
                               location="LATAM"))]
    same_class = {e.classification for e in evs}
    assert len(same_class) == 1
    evs.sort(key=lambda e: (PRIORITY.get(e.classification, 9), -e.rank_score, -e.score))
    assert evs[0].job.company == "Nearshore Co"


def test_prioridade_aparece_no_email():
    ev = Scorer(CFG, today=date(2026, 12, 5)).evaluate(job(company="Turing"))
    stats = {"date": "05/12/2026", "collected": 1, "title_ok": 1, "new": 1, "sources": {}}
    _, body = build_email([ev], [], stats, "tarde")
    assert "Prioridade: Empresa de talentos LATAM" in body
