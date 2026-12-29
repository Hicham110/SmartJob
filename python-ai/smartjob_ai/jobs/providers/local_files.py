"""Source « local » : offres déposées par l'utilisateur en JSON ou CSV dans ``LOCAL_JOBS_DIR``.

Utile pour importer un export d'un job board, des offres reçues par e-mail, ou
travailler hors-ligne. Colonnes / clés reconnues (insensibles à la casse) :
title|intitule|poste, company|entreprise, description, location|lieu, city|ville,
country|pays, contract_type|contrat, remote|teletravail, url|lien, salary|salaire,
published_at|date, id.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from smartjob_config.exceptions import ValidationError

from ...nlp import html_to_text
from ..models import JobOfferData, SearchCriteria, normalize_contract
from .base import JobProvider, parse_datetime

ALIASES = {
    "title": ("title", "intitule", "intitulé", "poste", "job_title", "name"),
    "company": ("company", "entreprise", "company_name", "societe", "société"),
    "description": ("description", "descriptif", "contents", "details"),
    "location": ("location", "lieu", "localisation"),
    "city": ("city", "ville"),
    "country": ("country", "pays"),
    "contract_type": ("contract_type", "contrat", "type_contrat", "job_type"),
    "remote": ("remote", "teletravail", "télétravail"),
    "url": ("url", "lien", "link"),
    "salary": ("salary", "salaire"),
    "published_at": ("published_at", "date", "date_publication", "created_at"),
    "external_id": ("id", "external_id", "reference", "référence"),
}


def _get(record: dict, field: str):
    lower = {str(k).lower().strip(): v for k, v in record.items()}
    for key in ALIASES[field]:
        if key in lower and lower[key] not in (None, ""):
            return lower[key]
    return None


def record_to_offer(record: dict, source: str = "local") -> JobOfferData:
    title = _get(record, "title")
    if not title:
        raise ValidationError("Offre sans intitulé", details={"record": {k: str(v)[:50] for k, v in record.items()}})
    remote_val = _get(record, "remote")
    remote = str(remote_val).strip().lower() in ("1", "true", "yes", "oui", "vrai", "remote", "full remote")
    location = _get(record, "location")
    city = _get(record, "city") or (str(location).split(",")[0].strip() if location else None)
    return JobOfferData(
        source=source,
        external_id=str(_get(record, "external_id")) if _get(record, "external_id") else None,
        title=str(title).strip(),
        company=_get(record, "company"),
        description=html_to_text(str(_get(record, "description") or "")),
        location=location,
        city=city,
        country=_get(record, "country"),
        contract_type=normalize_contract(str(_get(record, "contract_type") or ""), str(title)),
        remote=remote,
        url=_get(record, "url"),
        salary=_get(record, "salary"),
        published_at=parse_datetime(_get(record, "published_at")),
        tags=record.get("tags") if isinstance(record.get("tags"), list) else [],
        raw={"file_record": True, **{
            key: value for key, value in record.items()
            if key in {"application_email", "apply_email", "apply_url", "application_url"}
        }},
    )


def load_file(path: Path) -> list[JobOfferData]:
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("offers", payload.get("jobs", [])) if isinstance(payload, dict) else payload
    elif path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as fh:
            sample = fh.read(2048)
            fh.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            records = list(csv.DictReader(fh, dialect=dialect))
    else:
        return []
    return [record_to_offer(r) for r in records if isinstance(r, dict)]


class LocalFilesProvider(JobProvider):
    name = "local"
    description = "Fichiers JSON/CSV déposés dans le dossier des offres locales"

    def __init__(self, directory: Path | None = None, session=None):
        super().__init__(session)
        self.directory = Path(directory or self.settings.local_jobs_dir)

    def is_configured(self) -> bool:
        return self.directory.exists() and (any(self.directory.glob("*.json")) or any(self.directory.glob("*.csv")))

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        offers: list[JobOfferData] = []
        if not self.directory.exists():
            return offers
        for path in sorted(self.directory.iterdir()):
            if path.suffix.lower() in (".json", ".csv"):
                offers.extend(load_file(path))
        return offers


class DemoProvider(LocalFilesProvider):
    """Jeu de démonstration (entreprises et offres fictives) : data/samples/demo_jobs.json.

    Jamais activé par défaut ; à sélectionner explicitement (tests, démonstration hors-ligne)."""

    name = "demo"
    description = "Jeu de démonstration — offres FICTIVES (tests et démo hors-ligne)"

    def __init__(self, directory: Path | None = None, session=None):
        from smartjob_config import PROJECT_ROOT

        super().__init__(directory or PROJECT_ROOT / "data" / "samples", session)

    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        offers = super().search(criteria)
        for o in offers:
            o.source = self.name
        return offers
