"""API d'emploi Jooble Maroc et API de télétravail Himalayas."""
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from smartjob_config.exceptions import ConfigurationError, ExternalServiceError

from ...nlp import html_to_text
from ...skills import normalize
from ..models import JobOfferData, normalize_contract
from .base import JobProvider, parse_datetime


class RegionalJobBoard(JobProvider):
    def __init__(self, session=None):
        # La source suivante doit pouvoir travailler même si ce flux est limité.
        # Les erreurs 429 sont signalées, sans attendre indéfiniment Retry-After.
        super().__init__(session if session is not None else requests.Session())
        self.session.headers.setdefault("User-Agent", self.settings.http_user_agent)

    def search(self, criteria):
        limit = min(40, max(1, criteria.limit_per_source))
        offers = []
        self.report = {"pages_searched": 0, "failed_queries": 0}
        for page in (1, 2):
            try:
                rows = self.fetch(criteria, page, min(limit, 20))
                self.report["pages_searched"] += 1
            except ExternalServiceError:
                if not self.report["pages_searched"]:
                    raise
                self.report["failed_queries"] += 1
                break
            if not rows:
                break
            for row in rows:
                if isinstance(row, dict):
                    offer = self.normalize_offer(row)
                    if offer and offer.title:
                        offers.append(offer)
            if len(offers) >= limit:
                break
        return offers[:limit]


class JoobleProvider(RegionalJobBoard):
    name = "jooble"
    requires_credentials = True
    description = "Jooble Maroc — recherche d'offres (clé régionale requise)"
    URL = "https://ma.jooble.org/api/"

    def is_configured(self):
        return bool(self.settings.jooble_api_key.strip())

    def fetch(self, criteria, page, page_size):
        if not self.is_configured():
            raise ConfigurationError("Jooble Maroc : renseignez JOOBLE_API_KEY dans .env.")
        # La clé occupe une partie du chemin de l'URL. Garder les détails HTTP hors des journaux.
        url = self.URL + quote(self.settings.jooble_api_key.strip(), safe="")
        try:
            response = self.session.post(url, json={
                "keywords": criteria.query_string(),
                "location": criteria.cities[0] if criteria.cities else "Maroc",
                "page": page,
                "ResultOnPage": page_size,
            }, timeout=8, allow_redirects=False)
            if response.status_code != 200:
                raise ExternalServiceError(f"Jooble Maroc : réponse HTTP {response.status_code}.")
            return response.json().get("jobs", [])
        except (requests.RequestException, ValueError, AttributeError):
            raise ExternalServiceError("Jooble Maroc : requête échouée ou réponse illisible.") from None

    def normalize_offer(self, row):
        title = html_to_text(row.get("title") or "")
        location = row.get("location") or None
        # « Full-time » décrit des horaires, le titre ou un type explicite détermine le contrat.
        kind = row.get("type") or ""
        contract = normalize_contract(title) or normalize_contract(
            kind if normalize(kind) not in {"full-time", "full time", "fulltime"} else "")
        return JobOfferData(
            source=self.name, title=title, company=row.get("company") or None,
            external_id=str(row["id"]) if row.get("id") is not None else None,
            description=html_to_text(row.get("snippet") or ""), location=location,
            contract_type=contract, url=row.get("link"),
            remote="remote" in normalize(location or "") or "teletravail" in normalize(location or ""),
            published_at=parse_datetime(row.get("updated")), salary=row.get("salary") or None,
            raw={"publisher": row.get("source")},
        )


class HimalayasProvider(RegionalJobBoard):
    name = "himalayas"
    description = "Himalayas — offres à distance accessibles depuis le Maroc (sans clé obligatoire)"
    URL = "https://himalayas.app/jobs/api/search"

    def fetch(self, criteria, page, page_size):
        params = {"country": "MA", "page": page}
        if criteria.query_string():
            params["q"] = criteria.query_string()
        if criteria.contract_types and all(kind in {"Stage", "Stage PFE"} for kind in criteria.contract_types):
            params["employment_type"] = "Intern"
        key = self.settings.himalayas_api_key.strip()
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        return self._get_json(self.URL, params=params, headers=headers, timeout=8, allow_redirects=False).get("jobs", [])

    def normalize_offer(self, row):
        expiry = parse_datetime(row.get("expiryDate"))
        if expiry and expiry <= datetime.now(timezone.utc):
            return None
        title = html_to_text(row.get("title") or "")
        kind = row.get("employmentType") or ""
        contract = normalize_contract(title) or normalize_contract(kind if kind != "Full Time" else "")
        guid = row.get("guid")
        link = guid if isinstance(guid, str) and guid.startswith("https://himalayas.app/") else None
        return JobOfferData(
            source=self.name, title=title, company=row.get("companyName") or None,
            description=html_to_text(row.get("description") or row.get("excerpt") or ""),
            external_id=guid, location="Télétravail · Maroc", country="Maroc", remote=True,
            contract_type=contract, url=link or row.get("applicationLink"),
            published_at=parse_datetime(row.get("pubDate")), tags=row.get("categories") or [],
            raw={"apply_url": row.get("applicationLink")},
        )
