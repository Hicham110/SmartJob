"""Structures de données des offres et des critères de recherche."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from ..skills import normalize

CONTRACT_TYPES = ["CDI", "CDD", "Stage", "Stage PFE", "Alternance", "Freelance", "Intérim", "Temps partiel", "Autre"]

_CONTRACT_MAP = [
    (r"\b(stage|internship|intern|stagiaire|praktikum|werkstudent)\b", "Stage"),
    (r"\b(alternance|apprentissage|apprenti\w*|work[- ]study|contrat pro\w*|apprenticeship|ausbildung)\b", "Alternance"),
    (r"\b(cdi|permanent|full[_ -]?time|unbefristet|vollzeit|indefinite)\b", "CDI"),
    (r"\b(cdd|fixed[- ]term|temporary|befristet)\b", "CDD"),
    (r"\b(freelance|contractor|contract|independent|indépendant|freiberuflich)\b", "Freelance"),
    (r"\b(int[ée]rim|interim)\b", "Intérim"),
    (r"\b(part[_ -]?time|temps partiel|teilzeit)\b", "Temps partiel"),
]


def normalize_contract(*values: str | None) -> str | None:
    text = normalize(" ".join(v for v in values if v))
    if not text:
        return None
    contract = next((label for pattern, label in _CONTRACT_MAP if re.search(pattern, text)), None)
    explicit_pfe = {"pfe", "stage pfe", "stage de fin d'etudes", "stage de fin d’etudes", "final year internship"}
    if contract in (None, "Stage") and any(normalize(value) in explicit_pfe for value in values if value):
        return "Stage PFE"
    return contract


@dataclass
class SearchCriteria:
    keywords: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    domain: str | None = None
    countries: list[str] = field(default_factory=list)
    cities: list[str] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)
    contract_types: list[str] = field(default_factory=list)
    max_age_days: int | None = None
    remote_only: bool = False
    sources: list[str] = field(default_factory=list)
    limit_per_source: int = 50
    real_only: bool = False
    excluded_keys: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "SearchCriteria":
        def as_list(v):
            if v is None:
                return []
            if isinstance(v, str):
                return [x.strip() for x in v.split(",") if x.strip()]
            return [str(x).strip() for x in v if str(x).strip()]

        return cls(
            excluded_keys=as_list(data.get("excluded_keys")),
            real_only=data.get("real_only") is True,
            keywords=as_list(data.get("keywords")),
            technologies=as_list(data.get("technologies")),
            domain=(data.get("domain") or None),
            countries=as_list(data.get("countries")),
            cities=as_list(data.get("cities")),
            companies=as_list(data.get("companies")),
            contract_types=as_list(data.get("contract_types")),
            max_age_days=int(data["max_age_days"]) if data.get("max_age_days") else None,
            remote_only=bool(data.get("remote_only", False)),
            sources=[s.lower() for s in as_list(data.get("sources"))],
            limit_per_source=int(data.get("limit_per_source") or 50),
        )

    def query_terms(self) -> list[str]:
        terms = self.keywords + self.technologies
        if self.domain:
            terms.append(self.domain)
        return [t for t in dict.fromkeys(terms) if t]

    def query_string(self) -> str:
        return " ".join(self.keywords[:3] + self.technologies[:2]) or (self.domain or "")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class JobOfferData:
    source: str
    title: str
    company: str | None = None
    description: str = ""
    external_id: str | None = None
    location: str | None = None
    city: str | None = None
    country: str | None = None
    contract_type: str | None = None
    remote: bool = False
    url: str | None = None
    salary: str | None = None
    published_at: datetime | None = None
    tags: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    # enrichissement (analyzer)
    skills: list[str] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)
    analysis: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        key = "|".join([
            re.sub(r"[^a-z0-9]+", " ", normalize(self.title)).strip(),
            re.sub(r"[^a-z0-9]+", " ", normalize(self.company or "")).strip(),
            re.sub(r"[^a-z0-9]+", " ", normalize(self.city or self.location or "")).strip(),
        ])
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["published_at"] = self.published_at.isoformat() if self.published_at else None
        d["fingerprint"] = self.fingerprint
        return d


_PFE_TITLE = re.compile(
    r"\bp[. -]?f[. -]?e\b|\bfin\s+d['’ ]?etudes\b|\bfinal[- ]year\s+internship\b"
)
_PFE_DESCRIPTION = re.compile(
    r"\bstage\s+(?:de\s+)?(?:p[. -]?f[. -]?e|fin\s+d['’ ]?etudes)\b"
    r"|\bfinal[- ]year\s+internship\b"
)


def offer_contract(offer: JobOfferData) -> str | None:
    """Qualifie le contrat à partir du type annoncé et du texte de l'offre."""
    contract = normalize_contract(offer.contract_type) or normalize_contract(offer.title)
    # Un contrat structuré CDD/CDI prévaut sur un stage cité comme expérience.
    if contract not in (None, "Stage"):
        return contract
    if _PFE_TITLE.search(normalize(offer.title)):
        return "Stage PFE"
    if contract == "Stage":
        description = normalize(offer.description)
        for marker in _PFE_DESCRIPTION.finditer(description):
            prefix = description[max(0, marker.start() - 24):marker.start()]
            if not re.search(r"\b(?:pas|hors|experience en)\b[^.?!]*$", prefix):
                return "Stage PFE"
    return contract


def contract_matches(actual: str | None, requested: list[str]) -> bool:
    if not requested:
        return True
    wanted = {normalize(label) for label in requested}
    label = normalize(actual or "")
    return label in wanted or (label == "stage pfe" and "stage" in wanted)
