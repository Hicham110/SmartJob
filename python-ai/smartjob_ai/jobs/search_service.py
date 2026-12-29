"""Orchestration de la recherche d'offres : interrogation des sources, filtres,
analyse des exigences et détection des doublons."""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeout
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from rapidfuzz import fuzz, utils

from smartjob_config import get_settings
from smartjob_config.exceptions import SmartJobError

from ..skills import get_taxonomy, normalize
from .analyzer import analyze_offer
from .geography import PRIORITIES, geographic_fit
from .providers.web_search import make_web_providers
from .manual import manual_job_offer
from .models import JobOfferData, SearchCriteria, contract_matches, offer_contract
from .providers import PROVIDERS, get_provider

logger = logging.getLogger(__name__)

COUNTRY_SYNONYMS = {
    "maroc": ["maroc", "morocco", "casablanca", "rabat", "tanger", "tangier", "marrakech", "agadir", "fes", "kenitra"],
    "morocco": ["maroc", "morocco", "casablanca", "rabat", "tanger", "tangier", "marrakech", "agadir", "fes", "kenitra"],
    "france": ["france", "fr", "paris", "lyon", "toulouse", "marseille", "nantes", "lille", "bordeaux", "rennes",
               "montpellier", "strasbourg", "nice", "grenoble", "île-de-france", "ile-de-france"],
    "germany": ["germany", "allemagne", "deutschland", "berlin", "munich", "münchen", "hamburg", "frankfurt"],
    "allemagne": ["germany", "allemagne", "deutschland", "berlin", "munich", "münchen", "hamburg", "frankfurt"],
    "belgique": ["belgium", "belgique", "bruxelles", "brussels"],
    "suisse": ["switzerland", "suisse", "genève", "geneva", "zurich", "lausanne"],
    "canada": ["canada", "montréal", "montreal", "toronto", "québec", "vancouver"],
    "royaume-uni": ["united kingdom", "uk", "london", "royaume-uni", "england"],
    "usa": ["usa", "united states", "us", "new york", "san francisco", "états-unis"],
    "europe": ["europe", "emea", "eu"],
}
REMOTE_ANYWHERE = ("worldwide", "anywhere", "remote", "europe", "emea")


class JobSearchService:
    def __init__(self, providers: dict | None = None):
        self.settings = get_settings()
        self._providers = providers  # injection pour les tests

    def available_sources(self) -> list[dict]:
        infos = []
        for name in PROVIDERS:
            provider = get_provider(name)
            info = provider.info()
            info["enabled"] = name in self.settings.enabled_job_sources or (name in {"jooble", "apify", "jsearch"} and info["configured"])
            infos.append(info)
        return infos

    def _resolve(self, criteria: SearchCriteria):
        if self._providers is not None:
            return self._providers
        names = criteria.sources or self.settings.enabled_job_sources
        providers = {n: get_provider(n) for n in names if n in PROVIDERS and n != "web_search"}
        if not criteria.sources and self.settings.jooble_api_key.strip():
            providers.setdefault("jooble", get_provider("jooble"))
        if not criteria.sources:
            for name in ("jsearch", "apify"):
                provider = get_provider(name)
                if provider.is_configured():
                    providers.setdefault(name, provider)
        if "web_search" in names or not criteria.sources:
            providers.update(make_web_providers(self.settings))
        return providers

    # ---------------------------------------------------------------- recherche
    def search(self, criteria: SearchCriteria, *, manual_offer: dict | None = None) -> dict:
        providers = self._resolve(criteria)
        if criteria.real_only:
            providers = {name: provider for name, provider in providers.items() if name != "demo"}
        stats: dict[str, dict] = {}
        collected: list[JobOfferData] = []
        filtered = []
        if manual_offer is not None:
            submitted = manual_job_offer(manual_offer)
            collected.append(submitted)
            if contract_matches(offer_contract(submitted), criteria.contract_types):
                filtered.insert(0, submitted)
            stats["manual"] = {"fetched": 1, "error": None}
        target = self.settings.search_target
        excluded = set(criteria.excluded_keys)
        reached = False
        priority_sources = set(providers) & {"pole_digital", "inria", "jobicy"}
        pool = ThreadPoolExecutor(max_workers=max(1, len(providers)))
        try:
            futures = {pool.submit(self._collect, p, criteria, name): name for name, p in providers.items()}
            for fut in as_completed(futures, timeout=100):
                name = futures[fut]
                try:
                    offers, raw_count = fut.result()
                    stats[name] = {"fetched": raw_count, "error": None, **getattr(providers[name], "report", {})}
                    collected.extend(offers)
                    filtered.extend(o for o in offers if (not criteria.real_only or o.source != "demo")
                                    and o.fingerprint not in excluded and (o.url or "").split("#")[0] not in excluded
                                    and self.matches(o, criteria))
                    distinct, _ = self.deduplicate(filtered)
                    if len(distinct) >= target and priority_sources.issubset(stats):
                        reached = True
                        break
                except SmartJobError as exc:
                    logger.warning("Source %s indisponible : %s", name, exc.message)
                    stats[name] = {"fetched": 0, "error": exc.message, **getattr(providers[name], "report", {})}
                except Exception as exc:  # une source défaillante ne bloque pas la recherche
                    logger.exception("Erreur inattendue sur la source %s", name)
                    stats[name] = {"fetched": 0, "error": f"{type(exc).__name__}: {exc}"}
        except FuturesTimeout:
            pass
        finally:
            for future, name in futures.items():
                if name not in stats:
                    future.cancel()
                    stats[name] = {"fetched": 0, "error": None if reached else "Délai de recherche dépassé",
                                   "stopped_at_target": reached}
            pool.shutdown(wait=False, cancel_futures=True)
        unique, duplicates = self.deduplicate(filtered)
        unique.sort(key=lambda offer: (offer.source != "manual", PRIORITIES[geographic_fit(offer)]))
        before_limit = unique
        unique = unique[:target]
        for o in unique:
            o.contract_type = offer_contract(o)
            analyze_offer(o)
            o.analysis["geographic_fit"] = geographic_fit(o)
        official = [offer for offer in unique if offer.company and offer.url and (offer.source in
                    {"pole_digital", "inria", "greenhouse", "lever", "ashby", "smartrecruiters"} or offer.raw.get("extraction") == "json-ld")]
        for name, provider in providers.items():
            if stats[name].get("stopped_at_target") or stats[name].get("error"):
                continue
            titles = [normalize(title) for title in getattr(provider, "index_titles", [])]
            if not titles:
                continue
            verified = 0
            for offer in official:
                title, company = normalize(offer.title), normalize(offer.company or "")
                if len(title) >= 10 and len(company) >= 3 and any(
                    title in found and company in found for found in titles
                ):
                    sources = offer.raw.setdefault("discovered_via", [])
                    if name != offer.source and name not in sources:
                        sources.append(name)
                        verified += 1
            stats[name]["official_matches"] = verified
        unique.sort(key=lambda o: o.published_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        for name in stats:
            matching = sum(1 for o in filtered if o.source == name)
            stats[name]["kept"] = sum(1 for o in unique if o.source == name)
            stats[name]["filtered_out"] = max(0, stats[name]["fetched"] - matching - stats[name].get("query_duplicates", 0))
            distinct_count = sum(o.source == name for o in before_limit)
            stats[name]["over_target"] = distinct_count - stats[name]["kept"]
            stats[name]["duplicates"] = max(0, matching - distinct_count) + stats[name].get("query_duplicates", 0)
        logger.info("Recherche : %d offres collectées, %d retenues, %d doublons",
                    len(collected), len(unique), duplicates)
        return {
            "offers": [o.to_dict() for o in unique],
            "stats": stats,
            "total_fetched": len(collected),
            "after_filters": len(filtered),
            "duplicates_removed": duplicates,
            "criteria": criteria.to_dict(),
        }

    @staticmethod
    def _collect(provider, criteria, name):
        terms = criteria.query_terms()
        if name in {"remotive", "adzuna", "france_travail", "jooble", "himalayas"} and len(terms) > 1:
            results = []
            errors = []
            queries = terms[:3]
            pages = 0
            partial_failures = 0
            for term in queries:
                try:
                    results.extend(provider.search(replace(criteria, keywords=[term], technologies=[], domain=None)))
                    report = getattr(provider, "report", {})
                    pages += report.get("pages_searched", 0)
                    partial_failures += report.get("failed_queries", 0)
                except SmartJobError as exc:
                    errors.append(exc)
            if len(errors) == len(queries):
                raise errors[0]
            unique = {(job.external_id or job.fingerprint): job for job in results}
            provider.report = {"query_duplicates": len(results) - len(unique),
                               "queries": queries, "failed_queries": len(errors) + partial_failures}
            if pages:
                provider.report["pages_searched"] = pages
            return list(unique.values()), len(results)
        results = provider.search(criteria)
        return results, len(results)

    # ---------------------------------------------------------------- filtres
    @staticmethod
    def _contains_any(text: str, terms: list[str]) -> bool:
        low = normalize(text)
        return any(normalize(t) in low for t in terms)

    def matches(self, offer: JobOfferData, c: SearchCriteria) -> bool:
        haystack = f"{offer.title}\n{offer.description}\n{' '.join(offer.tags)}"
        terms = c.query_terms()
        if terms:
            tax = get_taxonomy()
            found = False
            low_haystack = normalize(haystack)
            extracted: dict | None = None
            for term in terms:
                keyword = normalize(term)
                if keyword.isalnum() and len(keyword) <= 3:
                    present = re.search(rf"\b{re.escape(keyword)}\b", low_haystack) is not None
                else:
                    present = keyword in low_haystack
                if present:
                    found = True
                    break
                canon = tax.canonical(term)
                if canon:
                    if extracted is None:
                        extracted = tax.extract(haystack, ("technical",))
                    if extracted.get(canon):
                        found = True
                        break
            if not found:
                return False
        location_blob = " ".join(x for x in (offer.location, offer.city, offer.country) if x)
        if c.remote_only and not offer.remote:
            return False
        if c.countries:
            synonyms = []
            for country in c.countries:
                synonyms += COUNTRY_SYNONYMS.get(normalize(country), [country])
            loc_ok = self._contains_any(location_blob, synonyms)
            anywhere = offer.remote and (not location_blob or self._contains_any(location_blob, list(REMOTE_ANYWHERE)))
            if not (loc_ok or anywhere):
                return False
        if c.cities:
            city_ok = self._contains_any(location_blob, c.cities)
            if not city_ok and not (offer.remote and not c.remote_only and self._contains_any(
                    location_blob, list(REMOTE_ANYWHERE))):
                return False
        if c.companies and not self._contains_any(offer.company or "", c.companies):
            return False
        if not contract_matches(offer_contract(offer), c.contract_types):
            return False
        if c.max_age_days and offer.published_at:
            if offer.published_at < datetime.now(timezone.utc) - timedelta(days=c.max_age_days):
                return False
        return True

    # ---------------------------------------------------------------- doublons
    @staticmethod
    def deduplicate(offers: list[JobOfferData], threshold: int = 90) -> tuple[list[JobOfferData], int]:
        """Doublons exacts (empreinte titre/entreprise/ville) puis approximatifs
        (même entreprise et intitulés proches à ``threshold`` % selon rapidfuzz)."""
        seen: dict[str, JobOfferData] = {}
        seen_urls: dict[str, str] = {}
        for o in offers:
            # Retirer le fragment pour comparer les liens de la même annonce.
            exact_url = o.url.split("#", 1)[0] if o.url else None
            fp = seen_urls.get(exact_url, o.fingerprint)
            prev = seen.get(fp)
            if prev is None or len(o.description) > len(prev.description):
                seen[fp] = o
            if exact_url:
                seen_urls[exact_url] = fp
        unique: list[JobOfferData] = []
        for o in seen.values():
            dup = False
            for kept in unique:
                same_company = normalize(o.company or "") == normalize(kept.company or "") and o.company
                if same_company and fuzz.token_set_ratio(o.title, kept.title, processor=utils.default_process) \
                        >= threshold and fuzz.partial_ratio(o.description[:500], kept.description[:500],
                                                            processor=utils.default_process) >= 85:
                    dup = True
                    break
            if not dup:
                unique.append(o)
        return unique, len(offers) - len(unique)
