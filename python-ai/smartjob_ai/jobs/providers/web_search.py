"""Découverte par moteur de recherche et lecture des annonces d'employeurs autorisés."""
from __future__ import annotations

import logging
import re
from datetime import date
from time import monotonic
import json
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from smartjob_config.exceptions import ExternalServiceError
from ..models import JobOfferData
from .base import JobProvider, parse_datetime
from .web_page import _find_job_posting, parse_job_page

logger = logging.getLogger(__name__)

JOB_BOARD_DOMAINS = {
    "linkedin": "linkedin.com", "indeed": "indeed.com", "indeed_maroc": "ma.indeed.com",
    "welcome": "welcometothejungle.com", "rekrute": "rekrute.com",
    "emploi_ma": "emploi.ma", "anapec": "anapec.org",
}
DOMAINS = {
    **JOB_BOARD_DOMAINS, "orange": "orange.jobs",
    "ocp": "careers.ocpgroup.ma", "capgemini": "careers.capgemini.com",
}


class WebSearchProvider(JobProvider):
    name = "web_search"
    description = "Annonces indexées et pages carrières autorisées (Brave Search ou Tavily)"
    requires_credentials = True

    def is_configured(self):
        return bool(self.settings.brave_search_api_key or self.settings.tavily_api_key)

    def search(self, criteria):
        raise NotImplementedError("Utiliser les connecteurs Web par domaine.")


def career_hosts(settings):
    hosts = (entry.strip().lower() for entry in settings.web_career_hosts.split(","))
    return {host for host in hosts if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", host)
            and not any(host == domain or host.endswith("." + domain)
                        for domain in JOB_BOARD_DOMAINS.values())}


def make_web_providers(settings):
    providers = {}
    domains = {**DOMAINS, **{host: host for host in sorted(career_hosts(settings) - set(DOMAINS.values()))}}
    if settings.brave_search_api_key:
        providers.update({name: IndexedDomainProvider(name, host) for name, host in domains.items()})
    if settings.tavily_api_key:
        providers["tavily"] = IndexedDomainProvider("tavily", tuple(dict.fromkeys(domains.values())))
    return providers


def build_queries(criteria, limit):
    terms = [" ".join(term.split())[:65] for term in criteria.query_terms() if term.strip()][:8] or [""]
    contract = next(iter(criteria.contract_types), "")
    contract_words = {"Stage": ("stage", "internship"), "Stage PFE": ("stage PFE", "final year internship"),
                      "Alternance": ("alternance", "work study"), "CDI": ("CDI", "permanent"),
                      "CDD": ("CDD", "fixed term")}.get(contract, (contract, contract))
    locations = [" ".join(location.split())[:45] for location in criteria.cities or criteria.countries]
    fr = " ".join(locations[:2]) or "Maroc"
    en = " ".join(locations[:2]) or "Morocco"
    variants = [(term, contract_words[0], fr, "fr") for term in terms[:2]]
    variants += [(term, contract_words[1], en, "en") for term in terms[:2]]
    variants += [(terms[0], contract_words[1], (en if locations else "remote Morocco"), "en")]
    variants += [(term, contract_words[0], fr, "fr") for term in terms[2:]]
    return list(dict.fromkeys(
        (" ".join(filter(None, (term, kind, place, "emploi" if lang == "fr" else "jobs"))), lang)
        for term, kind, place, lang in variants
    ))[:limit]


class IndexedDomainProvider(WebSearchProvider):
    def __init__(self, name, hosts):
        super().__init__()
        self.name = name
        self.hosts = (hosts,) if isinstance(hosts, str) else hosts
        self._robots = {}

    def _index(self, query, language, offset):
        if self.name == "tavily":
            # Aucun nouvel essai automatique pour cette requête facturable.
            try:
                response = requests.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {self.settings.tavily_api_key}"},
                    json={"query": query, "include_domains": list(self.hosts), "max_results": 20,
                          "search_depth": "basic", "include_answer": False, "include_raw_content": False},
                    timeout=8, allow_redirects=False,
                )
                if response.status_code != 200:
                    raise ExternalServiceError(f"Tavily : réponse HTTP {response.status_code}")
                payload = response.json()
            except (requests.RequestException, ValueError) as exc:
                raise ExternalServiceError("Tavily : requête échouée ou réponse illisible") from exc
            return payload.get("results", []), False
        payload = self._get_json(
            "https://api.search.brave.com/res/v1/web/search", timeout=8,
            params={"q": f"site:{self.hosts[0]} {query}", "count": 15, "offset": offset},
            headers={"X-Subscription-Token": self.settings.brave_search_api_key},
        )
        return (payload.get("web") or {}).get("results", []), bool(
            (payload.get("query") or {}).get("more_results_available"))

    def search(self, criteria):
        allowed = career_hosts(self.settings)
        queries = build_queries(criteria, 5 if self.name == "tavily" else 11)
        links = {}
        official_links = {}
        next_pages = []
        errors = []
        completed_pages = 0
        index_deadline = monotonic() + 55
        deadline = index_deadline + 30
        pages = [(query, language, 0) for query, language in queries]
        for round_pages in (pages, next_pages):
            for query, language, offset in round_pages:
                if monotonic() >= index_deadline:
                    break
                try:
                    items, more = self._index(query, language, offset)
                except ExternalServiceError as exc:
                    errors.append(exc)
                    continue
                completed_pages += 1
                if more and not offset:
                    next_pages.append((query, language, 1))
                for rank, item in enumerate(items):
                    url = item.get("url", "")
                    try:
                        parts = urlsplit(url)
                        host, port = parts.hostname or "", parts.port
                    except (ValueError, TypeError, AttributeError):
                        continue
                    if (parts.scheme != "https" or parts.username or parts.password or port
                            or not any(host == domain or host.endswith("." + domain) for domain in self.hosts)):
                        continue
                    links[url] = str(item.get("title") or "")[:400]
                    if host in allowed:
                        official_links[url] = min(rank, official_links.get(url, rank))

        offers = []
        candidates = sorted(official_links, key=official_links.get)
        for url in candidates[:min(25, max(1, criteria.limit_per_source))]:
            if monotonic() >= deadline:
                break
            try:
                offer = self._read_official(url)
                if offer:
                    offers.append(offer)
            except (requests.RequestException, ValueError, ExternalServiceError) as exc:
                logger.info("Annonce ignorée (%s) : %s", self.name, exc)
        self.index_titles = list(links.values())
        self.report = {
            "engine": "Tavily" if self.name == "tavily" else "Brave",
            "indexed": len(links), "verified_pages": len(offers), "queries": [query for query, _ in queries],
            "pages_searched": completed_pages, "failed_queries": len(errors),
            "budget_reached": monotonic() >= index_deadline and completed_pages < len(pages) + len(next_pages),
        }
        if errors and not completed_pages:
            raise errors[0]
        return offers

    def _read_official(self, url: str) -> JobOfferData | None:
        host = urlsplit(url).hostname
        if host not in self._robots:
            response = self.session.get(f"https://{host}/robots.txt", timeout=8, allow_redirects=False)
            if response.status_code not in (200, 404):
                return None
            rules = RobotFileParser()
            rules.parse(response.text.splitlines() if response.status_code == 200 else [])
            self._robots[host] = rules
        if not self._robots[host].can_fetch(self.settings.http_user_agent, url):
            return None
        with self.session.get(url, timeout=8, allow_redirects=False, stream=True) as response:
            response.raise_for_status()
            if response.status_code != 200:
                return None
            content = bytearray()
            for chunk in response.iter_content(chunk_size=32768):
                content.extend(chunk)
                if len(content) > 1_500_000:
                    return None
        text = bytes(content).decode(response.encoding or "utf-8", errors="replace")
        offer = parse_job_page(text, url)
        if offer.raw.get("extraction") != "json-ld" or not offer.title or not offer.description:
            return None
        # Vérifie la date de clôture publiée sur la page.
        structured = BeautifulSoup(text, "lxml").find_all("script", type="application/ld+json")
        for block in structured:
            try:
                job = _find_job_posting(json.loads(block.string or "{}"))
            except ValueError:
                continue
            if job:
                until = parse_datetime(job.get("validThrough"))
                if until and until.date() < date.today():
                    return None
                break
        offer.source = self.name
        return offer
