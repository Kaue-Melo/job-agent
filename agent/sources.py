"""Fontes gratuitas e permitidas de vagas remotas.

Cada coletor devolve uma lista de Job. Se uma fonte falhar (fora do ar,
formato mudou), o erro é registrado e as outras continuam rodando.
LinkedIn, Glassdoor e Jobright entram na fase 2, pelos alertas no Gmail.
"""
import html
import logging
import re
import time
from datetime import datetime, timezone

import feedparser
import requests

from .models import Job

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": "job-agent/1.0 (+https://github.com/Kaue-Melo)"}
TIMEOUT = 30


def clean_html(raw: str | None) -> str:
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>|<li[^>]*>", "\n", raw or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def parse_date(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e12 else value, tz=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fetch_remotive(cfg: dict) -> list[Job]:
    # A Remotive pede poucas chamadas por dia: 2 execuções estão dentro do uso razoável.
    r = requests.get("https://remotive.com/api/remote-jobs", params={"category": "data"},
                     headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return [
        Job(title=j.get("title", ""), company=j.get("company_name", ""), url=j.get("url", ""),
            description=clean_html(j.get("description")),
            location=j.get("candidate_required_location", ""), source="Remotive",
            published=parse_date(j.get("publication_date")))
        for j in r.json().get("jobs", [])
    ]


def fetch_remoteok(cfg: dict) -> list[Job]:
    r = requests.get("https://remoteok.com/api", headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    jobs = []
    for j in r.json():
        if not isinstance(j, dict) or "position" not in j:   # 1º item é o aviso legal
            continue
        jobs.append(Job(
            title=j.get("position", ""), company=j.get("company", ""),
            url=j.get("url") or j.get("apply_url", ""), description=clean_html(j.get("description")),
            location=j.get("location", ""), source="RemoteOK",
            published=parse_date(j.get("date") or j.get("epoch"))))
    return jobs


def fetch_weworkremotely(cfg: dict) -> list[Job]:
    r = requests.get("https://weworkremotely.com/remote-jobs.rss", headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    jobs = []
    for e in feedparser.parse(r.content).entries:
        company, _, title = e.get("title", "").partition(": ")
        if not title:
            company, title = "", company
        published = (datetime(*e.published_parsed[:6], tzinfo=timezone.utc)
                     if e.get("published_parsed") else None)
        jobs.append(Job(title=title, company=company, url=e.get("link", ""),
                        description=clean_html(e.get("summary")), location=e.get("region", ""),
                        source="We Work Remotely", published=published))
    return jobs


def _himalayas_job(j: dict) -> Job:
    restrictions = j.get("locationRestrictions") or []
    names = [x if isinstance(x, str) else x.get("name", "") for x in restrictions]
    return Job(
        title=j.get("title", ""), company=j.get("companyName", ""),
        url=j.get("applicationLink") or j.get("guid", ""),
        description=clean_html(j.get("description") or j.get("excerpt")),
        # Sem restrição na Himalayas = aceita qualquer país
        location=", ".join(n for n in names if n) or "Worldwide",
        source="Himalayas", published=parse_date(j.get("pubDate")))


def _get(url: str, params: dict | None = None, attempts: int = 4) -> requests.Response:
    """GET com espera e nova tentativa quando a API limita a taxa (HTTP 429)."""
    for attempt in range(1, attempts + 1):
        r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
        if r.status_code != 429 or attempt == attempts:
            r.raise_for_status()
            return r
        retry_after = r.headers.get("Retry-After", "")
        time.sleep(int(retry_after) if retry_after.isdigit() else 10 * attempt)
    raise RuntimeError("inalcançável")


def fetch_himalayas(cfg: dict) -> list[Job]:
    """Busca por termo (20 vagas por página), já filtrando vagas abertas ao país.
    Um termo que falha não descarta o que os outros já trouxeram."""
    run = cfg["run"]
    terms = run.get("search_terms") or ["data analyst"]
    country = run.get("search_country", "")
    pages = int(run.get("search_pages", 1))
    jobs, seen, failed = [], set(), []
    for term in terms:
        try:
            for page in range(1, pages + 1):
                params = {"q": term, "sort": "recent", "page": page}
                if country:
                    params["country"] = country
                batch = _get("https://himalayas.app/jobs/api/search", params).json().get("jobs", [])
                for j in batch:
                    guid = j.get("guid") or j.get("applicationLink")
                    if guid in seen:
                        continue
                    seen.add(guid)
                    jobs.append(_himalayas_job(j))
                if len(batch) < 20:      # última página deste termo
                    break
                time.sleep(1.5)          # educação com a API (limita ~50 chamadas seguidas)
        except Exception as exc:
            log.warning("Himalayas: termo %r falhou: %s", term, exc)
            failed.append(term)
    if failed and not jobs:
        raise RuntimeError(f"todos os termos falharam: {failed}")
    return jobs


def fetch_jobicy(cfg: dict) -> list[Job]:
    """Jobicy API v2: uma chamada por filtro em run.jobicy_queries."""
    queries = cfg["run"].get("jobicy_queries") or [{"industry": "data-science"}]
    jobs, seen = [], set()
    for q in queries:
        params = {"count": 100, **q}
        for j in _get("https://jobicy.com/api/v2/remote-jobs", params).json().get("jobs", []):
            if j.get("id") in seen:
                continue
            seen.add(j.get("id"))
            jobs.append(Job(
                title=html.unescape(j.get("jobTitle", "")), company=j.get("companyName", ""),
                url=j.get("url", ""), description=clean_html(j.get("jobDescription") or j.get("jobExcerpt")),
                location=j.get("jobGeo", ""), source="Jobicy", published=parse_date(j.get("pubDate"))))
        time.sleep(1)
    return jobs


SOURCES = {
    "remotive": fetch_remotive,
    "remoteok": fetch_remoteok,
    "weworkremotely": fetch_weworkremotely,
    "himalayas": fetch_himalayas,
    "jobicy": fetch_jobicy,
}


def collect(cfg: dict) -> tuple[list[Job], dict[str, str]]:
    """Roda as fontes listadas em run.sources e os alertas por e-mail.
    Devolve (vagas, status por fonte)."""
    jobs, status = [], {}
    for name in cfg["run"]["sources"]:
        try:
            found = SOURCES[name](cfg)
            jobs.extend(found)
            status[name] = f"{len(found)} vagas"
        except Exception as exc:  # uma fonte quebrada não derruba as outras
            log.warning("Fonte %s falhou: %s", name, exc)
            status[name] = f"ERRO: {exc.__class__.__name__}"
    if cfg.get("alerts", {}).get("enabled"):
        from .alerts import fetch_alerts
        try:
            for name, found in fetch_alerts(cfg).items():
                jobs.extend(found)
                status[name] = f"{len(found)} vagas"
        except Exception as exc:
            log.warning("Alertas por e-mail falharam: %s", exc)
            status["alertas"] = f"ERRO: {exc.__class__.__name__}"
    return jobs, status
