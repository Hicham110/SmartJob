"""Connecteurs vers des APIs officielles nécessitant des identifiants (gratuits).

* Adzuna        — https://developer.adzuna.com/  (ADZUNA_APP_ID / ADZUNA_APP_KEY)
* France Travail — https://francetravail.io/  API « Offres d'emploi v2 »
                  (FRANCE_TRAVAIL_CLIENT_ID / FRANCE_TRAVAIL_CLIENT_SECRET, scope api_offresdemploiv2 o2dsoffre)
"""
from __future__ import annotations

import time

import requests

from smartjob_config.exceptions import ConfigurationError, ExternalServiceError

from ...nlp import html_to_text
from ..models import JobOfferData, SearchCriteria, normalize_contract
from .base import JobProvider, parse_datetime

COUNTRY_CODES = {
    "france": "fr", "fr": "fr", "royaume-uni": "gb", "uk": "gb", "united kingdom": "gb", "gb": "gb",
    "allemagne": "de", "germany": "de", "de": "de", "espagne": "es", "spain": "es", "es": "es",
    "italie": "it", "italy": "it", "belgique": "be", "belgium": "be", "be": "be", "suisse": "ch",
    "switzerland": "ch", "ch": "ch", "pays-bas": "nl", "netherlands": "nl", "canada": "ca", "ca": "ca",
    "états-unis": "us", "etats-unis": "us", "usa": "us", "us": "us", "autriche": "at", "pologne": "pl",
    "inde": "in", "australie": "au", "brésil": "br", "mexique": "mx", "singapour": "sg", "afrique du sud": "za",
}


class AdzunaProvider(JobProvider):
    name = "adzuna"
    requires_credentials = True
    description = "Adzuna — agrégateur international (clé API gratuite requise)"
    URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"

    def is_configured(self) -> bool:
        return bool(self.settings.adzuna_app_id and self.settings.adzuna_app_key)

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        if not self.is_configured():
            raise ConfigurationError("Adzuna : ADZUNA_APP_ID et ADZUNA_APP_KEY doivent être renseignés dans .env")
        countries = [COUNTRY_CODES.get(c.lower(), c.lower()) for c in criteria.countries] or ["fr"]
        offers = []
        for country in dict.fromkeys(countries):
            params = {
                "app_id": self.settings.adzuna_app_id,
                "app_key": self.settings.adzuna_app_key,
                "results_per_page": min(50, criteria.limit_per_source),
                "what": criteria.query_string(),
                "content-type": "application/json",
            }
            if criteria.cities:
                params["where"] = criteria.cities[0]
            if criteria.max_age_days:
                params["max_days_old"] = criteria.max_age_days
            data = self._get_json(self.URL.format(country=country, page=1), params=params)
            for j in data.get("results", []):
                loc = (j.get("location") or {})
                area = loc.get("area") or []
                salary = None
                if j.get("salary_min"):
                    salary = f"{int(j['salary_min'])}–{int(j.get('salary_max') or j['salary_min'])} (estimation Adzuna)"
                offers.append(JobOfferData(
                    source=self.name,
                    external_id=str(j.get("id")),
                    title=html_to_text(j.get("title", "")),
                    company=(j.get("company") or {}).get("display_name"),
                    description=html_to_text(j.get("description", "")),
                    location=loc.get("display_name"),
                    city=area[-1] if len(area) > 1 else None,
                    country=area[0] if area else country.upper(),
                    contract_type=normalize_contract(j.get("contract_type"), j.get("contract_time"), j.get("title")),
                    url=j.get("redirect_url"),
                    salary=salary,
                    published_at=parse_datetime(j.get("created")),
                    raw={"category": (j.get("category") or {}).get("label")},
                ))
        return offers


class FranceTravailProvider(JobProvider):
    name = "france_travail"
    requires_credentials = True
    description = "France Travail — API officielle « Offres d'emploi v2 » (identifiants francetravail.io requis)"
    TOKEN_URL = "https://entreprise.francetravail.fr/connexion/oauth2/access_token"
    SEARCH_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
    CONTRACTS = {"CDI": "CDI", "CDD": "CDD", "Intérim": "MIS", "Freelance": "LIB", "Stage": None, "Alternance": None}

    _token: str | None = None
    _token_expiry: float = 0.0

    def is_configured(self) -> bool:
        return bool(self.settings.france_travail_client_id and self.settings.france_travail_client_secret)

    def _access_token(self) -> str:
        if self._token and time.time() < self._token_expiry - 30:
            return self._token
        try:
            resp = self.session.post(
                self.TOKEN_URL,
                params={"realm": "/partenaire"},
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.settings.france_travail_client_id,
                    "client_secret": self.settings.france_travail_client_secret,
                    "scope": "api_offresdemploiv2 o2dsoffre",
                },
                timeout=self.settings.http_timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ExternalServiceError(f"France Travail : authentification échouée ({exc})") from exc
        FranceTravailProvider._token = payload["access_token"]
        FranceTravailProvider._token_expiry = time.time() + int(payload.get("expires_in", 1499))
        return FranceTravailProvider._token

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        if not self.is_configured():
            raise ConfigurationError(
                "France Travail : FRANCE_TRAVAIL_CLIENT_ID et FRANCE_TRAVAIL_CLIENT_SECRET doivent être renseignés")
        params: dict = {"range": f"0-{min(149, criteria.limit_per_source - 1)}"}
        if criteria.query_string():
            params["motsCles"] = ",".join((criteria.keywords + criteria.technologies)[:5])
        contracts = [self.CONTRACTS.get(c) for c in criteria.contract_types if self.CONTRACTS.get(c)]
        if contracts:
            params["typeContrat"] = ",".join(contracts)
        if any(c in ("Alternance",) for c in criteria.contract_types):
            params["natureContrat"] = "E2,FS"  # contrats d'apprentissage / professionnalisation
        if criteria.max_age_days:
            params["publieeDepuis"] = min((d for d in (1, 3, 7, 14, 31) if d >= criteria.max_age_days), default=31)
        headers = {"Authorization": f"Bearer {self._access_token()}"}
        data = self._get_json(self.SEARCH_URL, params=params, headers=headers) or {}
        offers = []
        for j in data.get("resultats", []):
            lieu = j.get("lieuTravail") or {}
            libelle = lieu.get("libelle") or ""
            city = libelle.split(" - ", 1)[-1].title() if " - " in libelle else libelle or None
            competences = [c.get("libelle", "") for c in j.get("competences", []) or []]
            description = j.get("description", "")
            if competences:
                description += "\n\nCompétences :\n" + "\n".join(f"• {c}" for c in competences)
            if j.get("experienceLibelle"):
                description += f"\n\nExpérience : {j['experienceLibelle']}"
            offers.append(JobOfferData(
                source=self.name,
                external_id=j.get("id"),
                title=j.get("intitule", "").strip(),
                company=(j.get("entreprise") or {}).get("nom"),
                description=html_to_text(description),
                location=libelle or None,
                city=city,
                country="France",
                contract_type=normalize_contract(j.get("typeContratLibelle"), j.get("natureContrat"), j.get("intitule"))
                or j.get("typeContrat"),
                url=(j.get("origineOffre") or {}).get("urlOrigine")
                or f"https://candidat.francetravail.fr/offres/recherche/detail/{j.get('id')}",
                salary=(j.get("salaire") or {}).get("libelle"),
                published_at=parse_datetime(j.get("dateCreation")),
                raw={"romeCode": j.get("romeCode"), "secteur": j.get("secteurActiviteLibelle")},
            ))
        return offers
