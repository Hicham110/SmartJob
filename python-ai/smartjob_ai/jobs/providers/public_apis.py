"""Connecteurs vers des APIs publiques d'offres d'emploi, utilisables sans clé.

* Remotive   — https://remotive.com/api/remote-jobs (offres en télétravail)
* Arbeitnow  — https://www.arbeitnow.com/api/job-board-api (Europe, beaucoup d'Allemagne)
* The Muse   — https://www.themuse.com/api/public/jobs

Ces APIs sont documentées publiquement par leurs éditeurs pour un usage
programmatique ; leurs conditions d'utilisation (attribution, lien vers l'offre
d'origine) sont respectées en conservant l'URL source de chaque offre.
"""
from __future__ import annotations

from ...nlp import html_to_text
from ..models import JobOfferData, SearchCriteria, normalize_contract
from .base import JobProvider, parse_datetime


class RemotiveProvider(JobProvider):
    name = "remotive"
    description = "Remotive — offres en télétravail (API publique, sans clé)"
    URL = "https://remotive.com/api/remote-jobs"

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        params = {"limit": criteria.limit_per_source}
        query = criteria.query_string()
        if query:
            params["search"] = query
        data = self._get_json(self.URL, params=params)
        offers = []
        for j in data.get("jobs", []):
            loc = j.get("candidate_required_location") or "Remote"
            offers.append(JobOfferData(
                source=self.name,
                external_id=str(j.get("id")),
                title=j.get("title", "").strip(),
                company=j.get("company_name"),
                description=html_to_text(j.get("description", "")),
                location=loc,
                country=None if loc.lower() in ("worldwide", "anywhere") else loc,
                contract_type=normalize_contract(j.get("job_type")),
                remote=True,
                url=j.get("url"),
                salary=j.get("salary") or None,
                published_at=parse_datetime(j.get("publication_date")),
                tags=j.get("tags") or [],
                raw={"category": j.get("category"), "job_type": j.get("job_type")},
            ))
        return offers


class ArbeitnowProvider(JobProvider):
    name = "arbeitnow"
    description = "Arbeitnow — job board européen (API publique, sans clé)"
    URL = "https://www.arbeitnow.com/api/job-board-api"

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        offers: list[JobOfferData] = []
        page = 1
        # L'API ne propose pas de recherche plein texte : on pagine puis on filtre localement.
        while len(offers) < criteria.limit_per_source * 3 and page <= 3:
            data = self._get_json(self.URL, params={"page": page})
            batch = data.get("data", [])
            if not batch:
                break
            for j in batch:
                location = j.get("location") or ""
                offers.append(JobOfferData(
                    source=self.name,
                    external_id=j.get("slug"),
                    title=j.get("title", "").strip(),
                    company=j.get("company_name"),
                    description=html_to_text(j.get("description", "")),
                    location=location,
                    city=location.split(",")[0].strip() if location else None,
                    country="Germany" if location and "germany" in location.lower() else None,
                    contract_type=normalize_contract(" ".join(j.get("job_types") or []), j.get("title")),
                    remote=bool(j.get("remote")),
                    url=j.get("url"),
                    published_at=parse_datetime(j.get("created_at")),
                    tags=j.get("tags") or [],
                    raw={"job_types": j.get("job_types")},
                ))
            page += 1
        return offers


class TheMuseProvider(JobProvider):
    name = "themuse"
    description = "The Muse — offres internationales (API publique, sans clé)"
    URL = "https://www.themuse.com/api/public/jobs"

    CATEGORY_HINTS = {
        "data": "Data and Analytics", "machine learning": "Data and Analytics", "ia": "Data and Analytics",
        "ai": "Data and Analytics", "développeur": "Software Engineering", "developer": "Software Engineering",
        "software": "Software Engineering", "engineer": "Software Engineering", "devops": "IT",
    }

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        params: list[tuple[str, str | int]] = [("page", 0)]
        blob = " ".join(criteria.query_terms()).lower()
        cats = {cat for hint, cat in self.CATEGORY_HINTS.items() if hint in blob}
        for c in sorted(cats) or ["Software Engineering", "Data and Analytics"]:
            params.append(("category", c))
        for city in criteria.cities:
            params.append(("location", city))
        if criteria.contract_types and all(c.lower() in ("stage", "stage pfe", "alternance")
                                           for c in criteria.contract_types):
            params.append(("level", "Internship"))
        offers = []
        for page in range(2):
            params[0] = ("page", page)
            data = self._get_json(self.URL, params=params)
            for j in data.get("results", []):
                locations = [l.get("name", "") for l in j.get("locations", [])]
                loc = "; ".join(locations)
                levels = [l.get("name", "") for l in j.get("levels", [])]
                offers.append(JobOfferData(
                    source=self.name,
                    external_id=str(j.get("id")),
                    title=j.get("name", "").strip(),
                    company=(j.get("company") or {}).get("name"),
                    description=html_to_text(j.get("contents", "")),
                    location=loc or None,
                    city=locations[0].split(",")[0].strip() if locations else None,
                    country=locations[0].split(",")[-1].strip() if locations and "," in locations[0] else None,
                    contract_type=normalize_contract(" ".join(levels), j.get("type")),
                    remote=any("remote" in l.lower() or "flexible" in l.lower() for l in locations),
                    url=(j.get("refs") or {}).get("landing_page"),
                    published_at=parse_datetime(j.get("publication_date")),
                    tags=[c.get("name", "") for c in j.get("categories", [])],
                    raw={"levels": levels},
                ))
            if data.get("page_count", 1) <= page + 1:
                break
        return offers
