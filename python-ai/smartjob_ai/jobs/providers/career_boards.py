"""Offres des pages carrières publiques, à partir des flux officiels par entreprise."""
from __future__ import annotations

import logging
import re
from html import unescape
from time import monotonic

from smartjob_config.exceptions import ExternalServiceError

from ...nlp import html_to_text
from ...skills import normalize
from ..models import JobOfferData, contract_matches, normalize_contract, offer_contract
from .base import JobProvider, parse_datetime

logger = logging.getLogger(__name__)


class CareerBoardProvider(JobProvider):
    def _boards(self):
        for entry in getattr(self.settings, f"{self.name}_boards").split(","):
            slug, _, company = entry.strip().partition("=")
            if re.fullmatch(r"[A-Za-z0-9_-]+", slug.strip()):
                yield slug.strip(), company.strip() or slug.strip()

    def is_configured(self) -> bool:
        return any(self._boards())

    def search(self, criteria):
        offers = []
        errors = []
        successful = 0
        for slug, company in self._boards():
            try:
                offers.extend(self.read_board(slug, company))
                successful += 1
            except ExternalServiceError as exc:
                errors.append(exc)
                logger.warning("Page carrières %s/%s : %s", self.name, slug, exc)
        if errors and not successful:
            raise errors[0]
        return offers


class GreenhouseProvider(CareerBoardProvider):
    name = "greenhouse"
    description = "Greenhouse — offres des pages carrières configurées"

    def read_board(self, slug, company):
        data = self._get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                              params={"content": "true"})
        return [
            JobOfferData(
                source=self.name, external_id=f"{slug}:{job['id']}", title=job["title"], company=company,
                description=html_to_text(unescape(job.get("content") or "")),
                location=(job.get("location") or {}).get("name"), url=job.get("absolute_url"),
                remote="remote" in ((job.get("location") or {}).get("name") or "").lower(),
                contract_type=normalize_contract(job["title"]),
                published_at=parse_datetime(job.get("first_published")),
                raw={"greenhouse_board": slug, "greenhouse_job_id": job["id"]},
            )
            for job in data.get("jobs", []) if job.get("id") and job.get("title")
        ]


class LeverProvider(CareerBoardProvider):
    name = "lever"
    description = "Lever — offres des pages carrières configurées"

    def read_board(self, slug, company):
        jobs = self._get_json(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
        offers = []
        for job in jobs:
            if not job.get("id") or not job.get("text"):
                continue
            category = job.get("categories") or {}
            offers.append(JobOfferData(
                source=self.name, external_id=f"{slug}:{job['id']}", title=job["text"], company=company,
                description=html_to_text(job.get("description") or job.get("descriptionPlain") or ""),
                location=category.get("location"), url=job.get("hostedUrl") or job.get("applyUrl"),
                contract_type=normalize_contract(category.get("commitment"), job["text"]),
                remote=(job.get("workplaceType") or "").lower() == "remote",
                published_at=parse_datetime(job.get("createdAt") / 1000) if isinstance(job.get("createdAt"), int) else None,
                raw={"apply_url": job.get("applyUrl")},
            ))
        return offers


class AshbyProvider(CareerBoardProvider):
    name = "ashby"
    description = "Ashby — offres des pages carrières configurées"

    def read_board(self, slug, company):
        data = self._get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
        return [
            JobOfferData(
                source=self.name, external_id=job.get("id") or job.get("jobUrl"), title=job["title"], company=company,
                description=html_to_text(job.get("descriptionHtml") or job.get("descriptionPlain") or ""),
                location=job.get("location"), url=job.get("jobUrl") or job.get("applyUrl"),
                contract_type=normalize_contract(job.get("employmentType"), job["title"]),
                remote=bool(job.get("isRemote")) or job.get("workplaceType") == "Remote",
                published_at=parse_datetime(job.get("publishedAt")), raw={"apply_url": job.get("applyUrl")},
            )
            for job in data.get("jobs", []) if job.get("title") and job.get("isListed") is not False
        ]


class SmartRecruitersProvider(CareerBoardProvider):
    name = "smartrecruiters"
    description = "SmartRecruiters — offres publiques des employeurs au Maroc"
    URL = "https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    PAGE_SIZE = 20
    MAX_PAGES = 3
    MAX_DETAILS_PER_BOARD = 15

    def search(self, criteria):
        offers = []
        errors = []
        successful = 0
        deadline = monotonic() + 90
        for slug, company in self._boards():
            if monotonic() >= deadline:
                break
            try:
                board_offers, detail_errors = self._search_board(slug, company, criteria, deadline)
            except ExternalServiceError as exc:
                errors.append(exc)
                logger.warning("Page carrières SmartRecruiters/%s : %s", slug, exc)
                continue
            offers.extend(board_offers)
            errors.extend(detail_errors)
            successful += 1
        self.report = {"failed_queries": len(errors), "boards_searched": successful,
                       "budget_reached": monotonic() >= deadline}
        if errors and not successful:
            raise errors[0]
        return offers

    def _search_board(self, slug, company, criteria, deadline):
        endpoint = self.URL.format(slug=slug)
        postings = {}
        errors = []
        for page in range(self.MAX_PAGES):
            if monotonic() >= deadline:
                break
            offset = page * self.PAGE_SIZE
            try:
                payload = self._get_json(endpoint, params={"country": "ma", "offset": offset, "limit": self.PAGE_SIZE}, timeout=6)
            except ExternalServiceError as exc:
                if page == 0:
                    raise
                errors.append(exc)
                break
            rows = payload.get("content", [])
            for row in rows:
                identifier = str(row.get("id") or "")
                country = ((row.get("location") or {}).get("country") or "").lower()
                if identifier.isascii() and identifier.isdigit() and row.get("name") and country == "ma":
                    postings.setdefault(identifier, row)
            if not rows or offset + len(rows) >= payload.get("totalFound", offset + len(rows)):
                break

        terms = [normalize(term) for term in criteria.query_terms()]
        candidates = []
        for identifier, row in postings.items():
            job = self._offer(slug, company, identifier, row)
            actual = offer_contract(job)
            requested = criteria.contract_types
            # Un stage PFE peut être annoncé comme stage puis précisé dans la description.
            compatible = actual is None or contract_matches(actual, requested)
            possible_pfe = actual == "Stage" and "Stage PFE" in requested
            if compatible or possible_pfe:
                priority = sum(term in normalize(job.title) for term in terms)
                candidates.append((priority, identifier, row))

        candidates.sort(key=lambda candidate: candidate[0], reverse=True)
        limit = min(max(1, criteria.limit_per_source), self.MAX_DETAILS_PER_BOARD)
        offers = []
        for _, identifier, row in candidates[:limit]:
            if monotonic() >= deadline:
                break
            try:
                details = self._get_json(f"{endpoint}/{identifier}", timeout=6)
            except ExternalServiceError as exc:
                errors.append(exc)
                continue
            offer = self._offer(slug, company, identifier, {**row, **details})
            if offer.description:
                offers.append(offer)
        return offers, errors

    def _offer(self, slug, company, identifier, row):
        location = row.get("location") or {}
        title = row.get("name") or ""
        employment = (row.get("typeOfEmployment") or {}).get("label")
        sections = (row.get("jobAd") or {}).get("sections") or {}
        return JobOfferData(
            source=self.name, external_id=f"{slug}:{identifier}", title=title, company=company,
            description="\n\n".join(
                html_to_text((sections.get(section) or {}).get("text") or "")
                for section in ("jobDescription", "qualifications", "additionalInformation")
            ).strip(),
            city=location.get("city"), country="Maroc",
            location=", ".join(filter(None, (location.get("city"), "Maroc"))),
            url=f"https://jobs.smartrecruiters.com/{slug}/{identifier}",
            remote=location.get("remote") is True,
            contract_type=normalize_contract(title, employment),
            published_at=parse_datetime(row.get("releasedDate")),
        )
