"""Vagas dos alertas por e-mail (LinkedIn, Glassdoor, Jobright).

Lê o Gmail por IMAP, só leitura, com a mesma senha de app usada para enviar
o e-mail do turno. Remetentes, padrões de link e janela ficam em
config.yaml -> alerts. Cada plataforma vira uma fonte separada no status.

Os alertas trazem só título, empresa e local: a descrição completa fica na
página da vaga. Por isso essas vagas passam pelo filtro de título e de
elegibilidade por localização, e o score as marca como "Revisar".
"""
import email
import imaplib
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from urllib.parse import unquote

from bs4 import BeautifulSoup

from .models import Job

log = logging.getLogger(__name__)
IMAP_HOST = "imap.gmail.com"
# Textos de botão que não são o título da vaga
BUTTON_TEXT = re.compile(
    r"^(apply|easy apply|view( job)?|see (job|all|more)|ver vaga|candidatar|save|salvar|"
    r"apply now|learn more|\d+ (new )?jobs?|unsubscribe|manage alerts?)\b", re.I)
SEP = re.compile(r"\s*[·•|]\s*|\s+-\s+")


def _header(msg, name: str) -> str:
    return str(make_header(decode_header(msg.get(name, ""))))


def _body(msg, subtype: str) -> str:
    for part in msg.walk():
        if part.get_content_type() == f"text/{subtype}":
            charset = part.get_content_charset() or "utf-8"
            return part.get_payload(decode=True).decode(charset, errors="replace")
    return ""


def parse_linkedin_text(text: str, platform: dict, source: str, received: datetime | None) -> list[Job]:
    """Alerta do LinkedIn pela parte em texto puro, que é estável:

        Título
        Empresa
        Local
        [linhas extras: "Esta empresa está contratando", ...]
        Visualizar vaga: https://www.linkedin.com/comm/jobs/view/<id>/...
    """
    link_rx = re.compile(platform["link"], re.I)
    noise = re.compile(platform.get("noise", r"$^"), re.I)
    lines = [ln.strip() for ln in text.splitlines()]
    jobs, seen = [], set()
    for i, line in enumerate(lines):
        m = link_rx.search(line)
        if not m or m.group(1) in seen:
            continue
        fields, j = [], i - 1
        while j >= 0 and len(fields) < 3:
            ln = lines[j]
            if "http" in ln or ln.startswith("---"):
                break
            if ln and not noise.search(ln):
                fields.insert(0, ln)
            j -= 1
        if len(fields) < 2:
            continue
        title, company = fields[0], fields[1]
        location = fields[2] if len(fields) > 2 else ""
        seen.add(m.group(1))
        jobs.append(Job(title=title, company=company, url=platform["url"].format(id=m.group(1)),
                        description="", location=location, source=source,
                        published=received, title_only=True))
    return jobs


def parse_jobright_html(html: str, platform: dict, source: str, received: datetime | None) -> list[Job]:
    """Alerta do Jobright: cada card tem p#job-company-name, p#job-title e p#job-tag
    (local, salário, indicações)."""
    soup = BeautifulSoup(html, "html.parser")
    link_rx = re.compile(platform["link"], re.I)
    not_location = re.compile(r"[£$€]|/yr|/hr|referral|\bk\b", re.I)
    jobs, seen = [], set()
    for title_p in soup.find_all("p", id="job-title"):
        a = title_p.find("a", href=True)
        m = link_rx.search(a["href"]) if a else None
        if not m or m.group(1) in seen:
            continue
        company_p = title_p.find_previous("p", id="job-company-name")
        tags_box = title_p.find_next_sibling()
        tags = [t.get_text(" ", strip=True) for t in tags_box.find_all("p", id="job-tag")] if tags_box else []
        location = next((t for t in tags if not not_location.search(t)), "")
        seen.add(m.group(1))
        jobs.append(Job(title=title_p.get_text(" ", strip=True),
                        company=company_p.get_text(" ", strip=True) if company_p else "",
                        url=platform["url"].format(id=m.group(1)), description=" | ".join(tags),
                        location=location, source=source, published=received, title_only=True))
    return jobs


def _lines(node) -> list[str]:
    text = node.get_text("\n", strip=True)
    return [" ".join(t.split()) for t in text.split("\n") if t.strip()]


def parse_html_generic(html: str, platform: dict, source: str, received: datetime | None) -> list[Job]:
    """Extrai vagas do HTML de um alerta.

    Para cada link de vaga, sobe na árvore até o maior bloco que ainda só
    contém essa vaga (o "card"). Título = texto do link; as linhas seguintes
    do card são empresa e local.
    """
    soup = BeautifulSoup(html, "html.parser")
    link_rx = re.compile(platform["link"], re.I)

    def job_id(a) -> str | None:
        m = link_rx.search(unquote(a.get("href", "")))
        return m.group(1) if m else None

    anchors = [(a, job_id(a)) for a in soup.find_all("a", href=True)]
    anchors = [(a, i) for a, i in anchors if i]
    jobs, seen = [], set()
    for a, jid in anchors:
        if jid in seen:
            continue
        card = a
        while card.parent is not None:
            ids = {job_id(x) for x in card.parent.find_all("a", href=True)} - {None}
            if len(ids) > 1:
                break
            card = card.parent
        same = [x for x, i in anchors if i == jid]
        titles = [t for x in same for t in _lines(x) if not BUTTON_TEXT.search(t)]
        if not titles:
            continue
        title = titles[0]
        rest = [ln for ln in _lines(card) if ln != title and not BUTTON_TEXT.search(ln)]
        company, location = _company_location(rest, platform)
        seen.add(jid)
        url = platform.get("url", "{href}").format(id=jid, href=a["href"])
        jobs.append(Job(title=title, company=company, url=url, description="",
                        location=location, source=source, published=received,
                        title_only=True))
    return jobs


def _company_location(lines: list[str], platform: dict) -> tuple[str, str]:
    """Empresa e local nas linhas do card ("Empresa · Local" ou linhas separadas)."""
    loc_rx = re.compile(platform.get("location_hint", r"remot|brazil|brasil|latam|america|worldwide|anywhere|,"), re.I)
    parts = [p for ln in lines[:4] for p in SEP.split(ln) if p]
    company = next((p for p in parts if not loc_rx.search(p)), "")
    location = next((p for p in parts if p != company and loc_rx.search(p)), "")
    return company, location


PARSERS = {
    "linkedin_text": ("plain", parse_linkedin_text),
    "jobright_html": ("html", parse_jobright_html),
    "html": ("html", parse_html_generic),
}


def parse_message(msg, platform: dict, received: datetime | None) -> list[Job]:
    """Usa o leitor da plataforma; se não achar nada, tenta o genérico pelo HTML."""
    part, parser = PARSERS[platform.get("parser", "html")]
    jobs = parser(_body(msg, part), platform, platform["source"], received)
    if not jobs and parser is not parse_html_generic:
        jobs = parse_html_generic(_body(msg, "html"), platform, platform["source"], received)
    return jobs


def _link_shapes(html: str, limit: int = 8) -> list[str]:
    """Domínio + caminho (sem query, que pode ter token da conta) para ajustar o padrão."""
    shapes = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        m = re.match(r"https?://([^/?#]+)(/[^?#]*)?", a["href"])
        if m:
            shape = re.sub(r"\d{4,}|[0-9a-f]{16,}", "<id>", (m.group(1) + (m.group(2) or ""))[:80])
            if shape not in shapes:
                shapes.append(shape)
    return shapes[:limit]


def _all_mail(imap: imaplib.IMAP4_SSL) -> str:
    """Pasta "Todos os e-mails" (o nome muda com o idioma do Gmail; a flag \\All não)."""
    _, folders = imap.list()
    for raw in folders or []:
        line = raw.decode(errors="replace")
        if "\\All" in line:
            return line[line.rindex(' "/" ') + 5:] if ' "/" ' in line else line.split()[-1]
    return "INBOX"


def fetch_alerts(cfg: dict) -> dict[str, list[Job]]:
    """Vagas dos alertas recebidos nos últimos alerts.days dias, por plataforma."""
    acfg = cfg["alerts"]
    since = (datetime.now(timezone.utc) - timedelta(days=acfg["days"])).strftime("%d-%b-%Y")
    found: dict[str, list[Job]] = {name: [] for name in acfg["platforms"]}
    imap = imaplib.IMAP4_SSL(IMAP_HOST)
    try:
        imap.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
        imap.select(acfg.get("folder") or _all_mail(imap), readonly=True)
        for name, platform in acfg["platforms"].items():
            for sender in platform["from"]:
                _, data = imap.search(None, "SINCE", since, "FROM", f'"{sender}"')
                for num in data[0].split():
                    _, msg_data = imap.fetch(num, "(BODY.PEEK[])")   # PEEK: não marca como lido
                    msg = email.message_from_bytes(msg_data[0][1])
                    try:
                        received = parsedate_to_datetime(_header(msg, "Date"))
                    except (TypeError, ValueError):
                        received = None
                    jobs = parse_message(msg, platform, received)
                    log.info("%s: %d vagas em %r", name, len(jobs), _header(msg, "Subject")[:60])
                    body = _body(msg, "html")
                    if not jobs and body:
                        log.info("  sem vagas reconhecidas; links: %s", _link_shapes(body))
                    found[name].extend(jobs)
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    return found
