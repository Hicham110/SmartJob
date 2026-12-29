"""Import d'une offre depuis son URL (web scraping ciblé et respectueux).

1. vérification de ``robots.txt`` — refus si l'accès est interdit ;
2. téléchargement de la page (requests) ;
3. lecture des données structurées schema.org ``JobPosting`` (JSON-LD), publiées
   par la plupart des sites pour Google for Jobs ;
4. à défaut, extraction heuristique (titre, contenu principal) avec BeautifulSoup ;
5. option Playwright pour les pages rendues en JavaScript (si installé).
"""
from __future__ import annotations

import json
import logging

import requests
from bs4 import BeautifulSoup

from smartjob_config.exceptions import ExternalServiceError, ValidationError

from ...nlp import html_to_text
from ..models import JobOfferData, normalize_contract
from .base import build_session, is_allowed_by_robots, parse_datetime

logger = logging.getLogger(__name__)


def _find_job_posting(node):
    if isinstance(node, list):
        for item in node:
            found = _find_job_posting(item)
            if found:
                return found
    elif isinstance(node, dict):
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        if "JobPosting" in types:
            return node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                found = _find_job_posting(node[key])
                if found:
                    return found
    return None


def parse_job_page(html: str, url: str) -> JobOfferData:
    soup = BeautifulSoup(html, "lxml")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "{}")
        except json.JSONDecodeError:
            continue
        posting = _find_job_posting(data)
        if posting:
            org = posting.get("hiringOrganization") or {}
            loc = posting.get("jobLocation") or {}
            loc = loc[0] if isinstance(loc, list) and loc else loc
            addr = (loc.get("address") or {}) if isinstance(loc, dict) else {}
            if isinstance(addr, str):
                addr = {"addressLocality": addr}
            city = addr.get("addressLocality")
            country = addr.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name")
            salary = posting.get("baseSalary")
            if isinstance(salary, dict):
                value = salary.get("value") or {}
                if isinstance(value, dict):
                    salary = f"{value.get('minValue', '')}–{value.get('maxValue', value.get('value', ''))} " \
                             f"{salary.get('currency', '')}/{value.get('unitText', '')}".strip()
            emp = posting.get("employmentType")
            emp = " ".join(emp) if isinstance(emp, list) else emp
            return JobOfferData(
                source="web",
                external_id=str((posting.get("identifier") or {}).get("value", "")) if isinstance(
                    posting.get("identifier"), dict) else None,
                title=html_to_text(posting.get("title", "")),
                company=org.get("name") if isinstance(org, dict) else str(org),
                description=html_to_text(posting.get("description", "")),
                location=", ".join(x for x in (city, country) if x) or None,
                city=city,
                country=country,
                contract_type=normalize_contract(emp, posting.get("title")),
                remote=str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE",
                url=url,
                salary=salary if isinstance(salary, str) else None,
                published_at=parse_datetime(posting.get("datePosted")),
                raw={"extraction": "json-ld"},
            )
    # Heuristique sans données structurées
    title_tag = soup.find("h1") or soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag else ""
    main = soup.find("main") or soup.find("article") or soup.body
    if main is None or not title:
        raise ValidationError("Impossible d'identifier une offre d'emploi sur cette page", details={"url": url})
    for tag in main(["nav", "header", "footer", "script", "style", "form", "aside"]):
        tag.decompose()
    og_site = soup.find("meta", property="og:site_name")
    return JobOfferData(
        source="web",
        title=title[:300],
        company=og_site["content"] if og_site and og_site.get("content") else None,
        description=html_to_text(str(main))[:20000],
        url=url,
        raw={"extraction": "heuristic"},
    )


def fetch_html(url: str, use_browser: bool = False) -> str:
    if use_browser:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise ExternalServiceError("Playwright n'est pas installé (pip install -r requirements-optional.txt)") from exc
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=45000)
            html = page.content()
            browser.close()
            return html
    try:
        resp = build_session().get(url, timeout=20, headers={"Accept": "text/html"})
        resp.raise_for_status()
        return resp.text
    except requests.RequestException as exc:
        raise ExternalServiceError(f"Page inaccessible : {exc}", details={"url": url}) from exc


def import_offer_from_url(url: str, use_browser: bool = False) -> JobOfferData:
    if not url.lower().startswith(("http://", "https://")):
        raise ValidationError("URL invalide (http/https attendu)")
    if not is_allowed_by_robots(url):
        raise ValidationError("Le fichier robots.txt de ce site interdit la collecte automatique de cette page",
                              details={"url": url})
    return parse_job_page(fetch_html(url, use_browser), url)
