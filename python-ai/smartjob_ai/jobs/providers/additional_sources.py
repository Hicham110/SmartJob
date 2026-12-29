"""Sources publiques supplémentaires, sans clé et sans envoi de candidature."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from urllib.robotparser import RobotFileParser
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
import requests

from smartjob_config.exceptions import ExternalServiceError
from ...nlp import html_to_text
from ...skills import normalize
from ..models import JobOfferData, SearchCriteria, normalize_contract, contract_matches
from .base import JobProvider, parse_datetime


def _link(base: str, href: str, hosts: set[str]) -> str | None:
    if not isinstance(href, str) or any(c.isspace() or c == '\\' for c in href):
        return None
    try:
        url = urljoin(base, href)
        u = urlsplit(url)
        if u.scheme == "https" and u.hostname in hosts and not u.username and not u.password and u.port in (None, 443):
            return url
    except ValueError:
        pass
    return None


def _page(provider: JobProvider, url: str) -> BeautifulSoup:
    try:
        host = urlsplit(url).netloc
        cache = getattr(provider, "_robots_cache", None)
        if cache is None:
            cache = provider._robots_cache = {}
        if host not in cache:
            rules = provider.session.get(f"https://{host}/robots.txt",
                                         timeout=min(5, provider.settings.http_timeout), allow_redirects=False)
            if rules.status_code == 404:
                cache[host] = None
            elif rules.status_code == 200:
                parser = RobotFileParser()
                parser.parse(rules.text.splitlines())
                cache[host] = parser
            else:
                raise ExternalServiceError(f"{provider.name} : règles d’accès non vérifiables")
        if cache[host] is not None and not cache[host].can_fetch(provider.settings.http_user_agent, url):
            raise ExternalServiceError(f"{provider.name} : consultation automatisée non autorisée")
        # Fixed official endpoints; never follow a redirect to another host.
        resp = provider.session.get(url, timeout=min(7, provider.settings.http_timeout), allow_redirects=False)
        resp.raise_for_status()
        if resp.status_code != 200 or "html" not in resp.headers.get("Content-Type", "").lower():
            raise ExternalServiceError(f"{provider.name} : réponse HTML indisponible")
        return BeautifulSoup(resp.content, "html.parser")
    except requests.RequestException as exc:
        raise ExternalServiceError(f"{provider.name} : accès indisponible") from exc


def _internships(criteria: SearchCriteria) -> bool:
    return not criteria.contract_types or any(normalize(v) in {"stage", "stage pfe"} for v in criteria.contract_types)


def _today() -> date:
    return datetime.now(timezone.utc).date()


_MONTHS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()


def _closing_date(text: str) -> date | None:
    m = re.search(r"date\s+limite\s*:?\s*(\d{1,2})(?:/|\s+)([a-z]+|\d{1,2})(?:/|\s+)(20\d\d)", normalize(text))
    if not m:
        return None
    day, month, year = m.groups()
    try:
        return date(int(year), int(month) if month.isdigit() else _MONTHS.index(month) + 1, int(day))
    except ValueError:
        return None


class PoleDigitalProvider(JobProvider):
    name = "pole_digital"
    description = "Pôle Digital de l’Agriculture — campagnes de stages et PFE au Maroc"
    BOARD = "https://poledigital.ma/recrutements/"
    HOSTS = {"poledigital.ma", "www.poledigital.ma"}

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        if not _internships(criteria) or criteria.remote_only:
            return []
        soup = _page(self, self.BOARD)
        pages: dict[str, None] = {}
        for a in soup.find_all("a", href=True):
            url = _link(self.BOARD, a["href"], self.HOSTS)
            if url and re.fullmatch(r"/appel-a-candidatures-projets-de-fin-detudes-20\d\d/?", urlsplit(url).path):
                pages.setdefault(url, None)
        if not pages:
            return []
        result: dict[str, JobOfferData] = {}
        for url in list(pages)[:2]:
            article = _page(self, url)
            main = article.select_one("article") or article.select_one("main") or article
            text = main.get_text(" ", strip=True)
            deadline = _closing_date(text)
            if not deadline or deadline < _today():
                # Require a stated, non-expired campaign closing date.
                continue
            rabat = bool(re.search(r"\brabat\b", normalize(text)))
            for a in main.find_all("a", href=True):
                form = _link(url, a["href"], {"forms.gle", "docs.google.com"})
                if not form or not re.fullmatch(r"/(?:[A-Za-z0-9]+/?|forms/d/e/[A-Za-z0-9_-]+/viewform)", urlsplit(form).path):
                    continue
                label = ""
                for parent in a.parents:
                    if parent.name not in {"li", "p", "div"}:
                        continue
                    raw = parent.get_text(" ", strip=True)
                    if len(raw) > 520 or len(parent.find_all("a", href=True)) != 1:
                        break
                    candidate = re.split(r"\s*→\s*|\s*https?://|\s+forms\.gle/", raw, maxsplit=1)[0].strip()
                    candidate = re.sub(r"^\d{1,2}[.)]\s*", "", candidate)
                    if len(candidate) >= 25:
                        label = candidate.rstrip(" :–-")
                        break
                if not label:
                    continue
                result[form] = JobOfferData(
                    source=self.name, external_id=urlsplit(form).path, title=label,
                    company="Pôle Digital de l’Agriculture", country="Maroc",
                    city="Rabat" if rabat else None, location="Rabat, Maroc" if rabat else "Maroc",
                    contract_type="Stage PFE", url=form,
                    description=f"{label}. Stage PFE au Maroc. Date limite : {deadline:%d/%m/%Y}.",
                    raw={"apply_url": form, "source_url": url, "deadline": deadline.isoformat()},
                )
        return list(result.values())[:max(1, min(criteria.limit_per_source, 50))]


class InriaProvider(JobProvider):
    name = "inria"
    description = "Inria — annonces officielles de stages et d’emplois de recherche en France"
    BOARD = "https://jobs.inria.fr/public/classic/fr/offres?locale=fr"
    HOSTS = {"jobs.inria.fr", "recrutement.inria.fr"}

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        if criteria.remote_only:
            return []
        page = _page(self, self.BOARD)
        result: dict[str, JobOfferData] = {}
        for a in page.find_all("a", href=True):
            link = _link(self.BOARD, a["href"], self.HOSTS)
            ref = re.search(r"/offres/(20\d\d-\d+)/?$", urlsplit(link).path) if link else None
            title = a.get_text(" ", strip=True)
            if not ref or not title or title == ref[1]:
                continue
            for parent in a.parents:
                card = parent.get_text(" ", strip=True)
                if len(card) > 1700:
                    break
                if len(set(re.findall(r"20\d\d-\d{3,}", card))) > 1:
                    break
                m = re.search(r"Date limite pour postuler\s*:\s*(20\d\d-\d\d-\d\d)", card, re.I)
                if not m:
                    continue
                deadline = parse_datetime(m[1])
                if not deadline or deadline.date() < _today():
                    break
                contract = normalize_contract(title)
                if not contract_matches(contract, criteria.contract_types):
                    break
                city_match = re.search(r"Ville\s*:\s*(.*?)(?:\s+Équipe|\s+Equipe|\s+Date limite)", card, re.I)
                city = city_match[1].strip() if city_match else None
                result[ref[1]] = JobOfferData(
                    source=self.name, external_id=ref[1], title=title, company="Inria",
                    description=card[:1600], city=city, country="France",
                    location=f"{city}, France" if city else "France",
                    contract_type=contract, url=link,
                    raw={"apply_url": link, "deadline": deadline.date().isoformat()},
                )
                break
        # The global SmartJob filters still decide which offers suit the CV.
        return list(result.values())[:max(1, min(criteria.limit_per_source, 100))]


class JobicyProvider(JobProvider):
    name = "jobicy"
    description = "Jobicy — offres récentes en télétravail (API publique)"
    URL = "https://jobicy.com/api/jobs"

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        # International remote feed should not crowd out dedicated PFE sources.
        if criteria.contract_types and all(normalize(v) in {"stage", "stage pfe", "alternance"} for v in criteria.contract_types):
            return []
        data = self._get_json(self.URL, timeout=7, params={"count": 100}, allow_redirects=False)
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise ExternalServiceError("jobicy : format de réponse inattendu")
        offers = []
        seen = set()
        cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        for j in data["jobs"]:
            if not isinstance(j, dict):
                continue
            link = _link(self.URL, j.get("url"), {"jobicy.com", "www.jobicy.com"})
            title, loc = j.get("jobTitle"), j.get("jobGeo")
            published = parse_datetime(j.get("pubDate"))
            if (not link or link in seen or not isinstance(title, str) or not title.strip()
                    or not isinstance(loc, str) or not loc.strip() or not published or published < cutoff):
                continue
            seen.add(link)
            kind = j.get("jobType")
            if isinstance(kind, list):
                kind = " ".join(k for k in kind if isinstance(k, str))
            elif not isinstance(kind, str):
                kind = ""
            description = j.get("jobExcerpt") or ""
            offers.append(JobOfferData(
                source=self.name, external_id=str(j["id"]) if j.get("id") is not None else link,
                title=title.strip(), company=j.get("companyName") if isinstance(j.get("companyName"), str) else None,
                description=html_to_text(description) if isinstance(description, str) else "",
                location=loc, remote=True, url=link, published_at=published,
                contract_type=normalize_contract(kind, title), raw={"apply_url": link},
            ))
        return offers
