"""Paramètres applicatifs modifiables depuis l'interface (stockés en base).

Les secrets (clés API) restent exclusivement dans ``.env`` et ne sont jamais
stockés en base ni renvoyés par l'API : seule leur présence est indiquée.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from smartjob_config import get_settings
from smartjob_config.exceptions import ValidationError
from smartjob_db.models import AppSetting

from smartjob_ai.jobs.providers import PROVIDERS as JOB_PROVIDERS
from smartjob_ai.llm.providers import PROVIDERS as LLM_PROVIDERS
from smartjob_ai.matching.matcher import DEFAULT_WEIGHTS

DEFAULTS = {
    "llm": {"provider": None, "model": None, "temperature": None, "tone": "professionnel"},
    "matching": {"weights": DEFAULT_WEIGHTS, "top_n": 3, "min_score": 50.0},
    "search": {"sources": None, "limit_per_source": 50},
}


def get_all(db: Session) -> dict:
    s = get_settings()
    stored = {row.key: row.value for row in db.query(AppSetting).all()}
    result = {}
    for key, default in DEFAULTS.items():
        result[key] = {**default, **(stored.get(key) or {})}
    result["llm"]["effective_provider"] = result["llm"]["provider"] or s.llm_provider
    result["llm"]["available_providers"] = list(LLM_PROVIDERS)
    result["llm"]["keys_configured"] = {
        "anthropic": bool(s.anthropic_api_key), "openai": bool(s.openai_api_key),
        "mistral": bool(s.mistral_api_key), "ollama": True, "template": True,
    }
    result["search"]["effective_sources"] = result["search"]["sources"] or s.enabled_job_sources
    result["search"]["available_sources"] = list(JOB_PROVIDERS)
    return result


def update(db: Session, key: str, value: dict) -> dict:
    if key not in DEFAULTS:
        raise ValidationError(f"Paramètre inconnu : {key}")
    allowed = set(DEFAULTS[key])
    clean = {k: v for k, v in value.items() if k in allowed}
    if key == "llm" and clean.get("provider") and clean["provider"] not in LLM_PROVIDERS:
        raise ValidationError(f"Fournisseur LLM inconnu : {clean['provider']}")
    if key == "search" and clean.get("sources"):
        unknown = [x for x in clean["sources"] if x not in JOB_PROVIDERS]
        if unknown:
            raise ValidationError(f"Sources inconnues : {', '.join(unknown)}")
    if key == "matching" and clean.get("weights"):
        w = clean["weights"]
        if set(w) - set(DEFAULT_WEIGHTS) or any(float(v) < 0 for v in w.values()) or sum(w.values()) <= 0:
            raise ValidationError("Pondérations invalides")
    row = db.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value={})
        db.add(row)
    row.value = {**(row.value or {}), **clean}
    db.flush()
    return get_all(db)[key]


def llm_overrides(db: Session) -> dict:
    llm = get_all(db)["llm"]
    return {k: llm.get(k) for k in ("provider", "model", "temperature") if llm.get(k) not in (None, "")}
