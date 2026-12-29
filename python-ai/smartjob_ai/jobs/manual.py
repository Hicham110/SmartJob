"""Ajout ponctuel d'une annonce fournie par le candidat."""
from __future__ import annotations

from urllib.parse import urlsplit

from smartjob_config.exceptions import ValidationError

from .models import JobOfferData, normalize_contract


def validate_manual_offer(record: dict) -> dict:
    if not isinstance(record, dict):
        raise ValidationError("Les champs de l’annonce sont invalides.")

    limits = {"title": 300, "company": 200, "description": 20_000, "url": 1_000}
    values: dict[str, str] = {}
    for field, limit in limits.items():
        value = record.get(field, "")
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise ValidationError(f"Le champ {field} doit contenir au plus {limit} caractères.")
        values[field] = value.strip()

    if not all(values[k] for k in ("title", "description", "url")):
        raise ValidationError("Renseignez le titre, le lien et la description de l’annonce.")

    url = values["url"]
    try:
        parts = urlsplit(url)
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username or parts.password
                or any(c.isspace() or ord(c) < 32 or c == "\\" for c in url)):
            raise ValueError("URL invalide")
    except ValueError as exc:
        raise ValidationError("L’annonce doit avoir un lien HTTP ou HTTPS valide.") from exc
    return values


def manual_job_offer(record: dict) -> JobOfferData:
    data = validate_manual_offer(record)
    return JobOfferData(
        source="manual", title=data["title"], company=data["company"] or None,
        description=data["description"], url=data["url"], contract_type=normalize_contract(data["title"]),
    )
