"""Leitores de alerta, com trechos no formato real dos e-mails (links encurtados)."""
from email.message import EmailMessage

from agent.alerts import parse_html_generic, parse_message
from agent.main import load_config

PLATFORMS = load_config()["alerts"]["platforms"]

LINKEDIN_TEXT = """Seu alerta de vaga para Gestão de dados em: Dinamarca foi criado
Uma nova vaga corresponde às suas preferências.
Gerenciar alertas: https://www.linkedin.com/comm/jobs/alerts?x=1

Data Analyst (m/f/d)
MERKUR GROUP
Lübbecke
Visualizar vaga: https://www.linkedin.com/comm/jobs/view/4488290465/?trackingId=abc

---------------------------------------------------------

Novas vagas dos seus outros alertas

Vagas de <strong class="font-bold">Gestão de dados</strong> em: Alemanha

BI Analyst
Haystack
América Latina

Esta empresa está contratando
Visualizar vaga: https://www.linkedin.com/comm/jobs/view/4489531516/?trackingId=def

---------------------------------------------------------

Ver todas as vagas no LinkedIn: https://www.linkedin.com/comm/jobs/search-results/?x=1
"""

JOBRIGHT_HTML = """<html><body>
<p id="alert-section-title">Jobright Instant Alert</p>
<a href="https://jobright.ai/jobs/info/6af395b2769e9374033c7dfa?utm_source=1121"><table><tr><td>
  <p id="job-company-name">Jane Street</p>
  <p id="job-company-categories">Finance · Late Stage</p>
  <p id="job-match-percentage"><span>78%</span></p>
  <p id="job-title"><a href="https://jobright.ai/jobs/info/6af395b2769e9374033c7dfa?utm_source=1121">Data Engineer</a></p>
  <table><tr><td><p id="job-tag">£45K/yr - £45K/yr</p><p id="job-tag">Remote</p><p id="job-tag">5+ referrals</p></td></tr></table>
  <a id="apply-now-button" href="https://jobright.ai/jobs/info/6af395b2769e9374033c7dfa">APPLY NOW</a>
</td></tr></table></a>
<a href="https://jobright.ai/jobs/recommend">View More Opportunities</a>
</body></html>"""


def message(plain: str = "", html: str = "") -> EmailMessage:
    msg = EmailMessage()
    msg.set_content(plain or "texto")
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def test_linkedin_pelo_texto():
    jobs = parse_message(message(LINKEDIN_TEXT), PLATFORMS["linkedin"], None)
    assert [(j.title, j.company, j.location) for j in jobs] == [
        ("Data Analyst (m/f/d)", "MERKUR GROUP", "Lübbecke"),
        ("BI Analyst", "Haystack", "América Latina"),
    ]
    assert jobs[0].url == "https://www.linkedin.com/jobs/view/4488290465/"
    assert all(j.title_only and j.source == "LinkedIn" for j in jobs)


def test_jobright_pelo_html():
    jobs = parse_message(message(html=JOBRIGHT_HTML), PLATFORMS["jobright"], None)
    assert [(j.title, j.company, j.location) for j in jobs] == [("Data Engineer", "Jane Street", "Remote")]
    assert jobs[0].url == "https://jobright.ai/jobs/info/6af395b2769e9374033c7dfa"


def test_generico_le_card_de_html():
    html = """<table><tr><td><a href="https://www.glassdoor.com/partner/jobListing.htm?jobListingId=1009">BI Analyst</a>
    <p>Acme · Remote</p></td></tr></table>"""
    jobs = parse_html_generic(html, PLATFORMS["glassdoor"], "Glassdoor", None)
    assert [(j.title, j.company, j.location) for j in jobs] == [("BI Analyst", "Acme", "Remote")]


def test_email_sem_vagas_devolve_lista_vazia():
    assert parse_message(message("Novidades da empresa"), PLATFORMS["glassdoor"], None) == []
