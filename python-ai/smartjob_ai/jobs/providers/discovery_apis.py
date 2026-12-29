"""Découverte d'annonces via JSearch et l'Actor Fantastic Jobs."""
import re
from urllib.parse import urlsplit

import requests

from smartjob_config.exceptions import ConfigurationError, ExternalServiceError
from ..models import JobOfferData
from .base import JobProvider, parse_datetime


def public_link(value):
    if isinstance(value, str) and value.startswith(("https://", "http://")):
        try:
            if urlsplit(value).hostname:
                return value
        except ValueError:
            pass
    return None


class JSearchProvider(JobProvider):
    name = "jsearch"
    description = "JSearch via RapidAPI — recherche au Maroc"
    requires_credentials = True

    def is_configured(self):
        return bool(self.settings.rapidapi_key.strip())

    def search(self, criteria):
        if not self.is_configured():
            raise ConfigurationError("JSearch : clé RapidAPI manquante.")
        host = "jsearch.p.rapidapi.com"
        place = next(iter(criteria.cities), "Maroc")
        query = " ".join(filter(None, [criteria.query_string(), *criteria.contract_types[:1], place]))
        params = {"query": query, "country": "ma", "num_pages": 1}
        headers = {"X-RapidAPI-Key": self.settings.rapidapi_key, "X-RapidAPI-Host": host}
        offers = []
        self.report = {"pages_searched": 0}
        for _ in range(2):
            try:
                response = self._get_json(f"https://{host}/search-v2", params=params, headers=headers,
                                          timeout=10, allow_redirects=False)
                data = response.get("data") if isinstance(response, dict) else None
                if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
                    raise ExternalServiceError("JSearch : réponse inattendue.")
            except ExternalServiceError:
                if not offers:
                    raise
                self.report["failed_queries"] = 1
                break
            self.report["pages_searched"] += 1
            for row in data["jobs"]:
                if not isinstance(row, dict) or not row.get("job_title"):
                    continue
                url = public_link(row.get("job_apply_link")) or public_link(row.get("job_google_link"))
                if url:
                    offers.append(JobOfferData(source=self.name, title=row["job_title"], company=row.get("employer_name"),
                        external_id=row.get("job_id"), description=row.get("job_description") or "", url=url,
                        city=row.get("job_city"), country=row.get("job_country"), location=row.get("job_location"),
                        remote=row.get("job_is_remote") is True, published_at=parse_datetime(row.get("job_posted_at_datetime_utc")),
                        raw={"publisher": row.get("job_publisher")}))
            cursor = data.get("cursor")
            if not cursor or cursor == params.get("cursor") or len(offers) >= criteria.limit_per_source:
                break
            params["cursor"] = cursor
        return offers[:criteria.limit_per_source]


class ApifyProvider(JobProvider):
    name = "apify"
    requires_credentials = True
    description = "Apify — annonces Fantastic Jobs au Maroc"

    def is_configured(self):
        return bool(self.settings.apify_token.strip() and self.settings.apify_actor_id.strip())

    def search(self, criteria):
        if not self.is_configured():
            raise ConfigurationError("Apify : token ou identifiant de l’Actor manquant.")
        actor = self.settings.apify_actor_id.strip().replace("/", "~")
        if not re.fullmatch(r"[\w-]+(?:~[\w-]+)?", actor):
            raise ConfigurationError("Apify : identifiant de l’Actor invalide.")
        limit = max(10, min(50, criteria.limit_per_source))
        payload = {"limit": limit, "locationSearch": criteria.cities or ["Morocco"], "descriptionType": "text"}
        if criteria.query_terms():
            payload["descriptionSearch"] = criteria.query_terms()[:3]
        try:
            # Une seule exécution facturable, sans relance automatique du POST.
            resp = requests.post(f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
                headers={"Authorization": f"Bearer {self.settings.apify_token}"},
                params={"timeout": 55, "maxItems": limit}, json=payload, timeout=(5, 65), allow_redirects=False)
            if resp.status_code not in (200, 201):
                raise ExternalServiceError(f"Apify : HTTP {resp.status_code}.")
            rows = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ExternalServiceError("Apify : appel interrompu ou réponse invalide.") from exc
        if not isinstance(rows, list):
            raise ExternalServiceError("Apify : liste d’annonces attendue.")
        offers = []
        for row in rows:
            if not isinstance(row, dict) or not row.get("title") or not public_link(row.get("url")):
                continue
            places = [p for p in row.get("locations_derived") or [] if isinstance(p, str)]
            offers.append(JobOfferData(source=self.name, title=row["title"], company=row.get("organization"),
                description=row.get("description_text") or "", external_id=str(row.get("id") or "") or None,
                url=row["url"], location=", ".join(places) or None, remote=row.get("location_type") == "TELECOMMUTE",
                published_at=parse_datetime(row.get("date_posted"))))
        return offers[:criteria.limit_per_source]
