"""Façade des modules IA utilisée par les endpoints appelés par les agents JADE."""
from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

from smartjob_config import get_settings
from smartjob_config.exceptions import ConfigurationError, NotFoundError, ValidationError

from smartjob_ai.adaptation.cv_adapter import CVAdapter
from smartjob_ai.cv.extractor import SUPPORTED_EXTENSIONS, extract_file, ocr_available
from smartjob_ai.cv.parser import CVParser
from smartjob_ai.documents import renderers
from smartjob_ai.jobs.models import SearchCriteria
from smartjob_ai.jobs.providers.web_page import import_offer_from_url
from smartjob_ai.jobs.analyzer import analyze_offer
from smartjob_ai.jobs.search_service import JobSearchService
from smartjob_ai.letters.generator import CoverLetterGenerator
from smartjob_ai.llm.providers import get_llm
from smartjob_ai.matching import semantic
from smartjob_ai.matching.matcher import HybridMatcher

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _parser() -> CVParser:
    return CVParser()


def _safe_path(path: str) -> Path:
    """N'autorise que les fichiers du dossier d'upload (évite la lecture de fichiers arbitraires)."""
    settings = get_settings()
    p = Path(path).resolve()
    allowed = [Path(settings.uploads_dir).resolve()]
    if not any(p.is_relative_to(a) for a in allowed):
        raise ValidationError("Chemin de CV non autorisé (le fichier doit être dans le dossier d'upload)")
    if not p.exists():
        raise NotFoundError(f"Fichier introuvable : {p.name}")
    if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValidationError(f"Extension non supportée : {p.suffix}")
    return p


def parse_cv(file_path: str) -> dict:
    path = _safe_path(file_path)
    extraction = extract_file(path)
    profile = _parser().parse(extraction.text)
    profile["derived"]["uploaded_cv"] = path.name
    profile["derived"]["extraction"] = extraction.to_dict()
    return {"profile": profile, "extraction": extraction.to_dict(), "raw_text": extraction.text,
            "source_filename": re.sub(r"^[0-9a-f]{12}_", "", path.name), "source_path": str(path)}


def search_jobs(criteria: dict) -> dict:
    return JobSearchService().search(SearchCriteria.from_dict(criteria), manual_offer=criteria.get("manual_offer"))


def import_offer(url: str, use_browser: bool = False) -> dict:
    offer = analyze_offer(import_offer_from_url(url, use_browser))
    return {"offers": [offer.to_dict()]}


def match(profile: dict, offers: list[dict], preferences: dict | None, weights: dict | None) -> list[dict]:
    return HybridMatcher(weights).match(profile, offers, preferences)


def _llm(overrides: dict | None):
    options = dict(overrides or {})
    options["timeout"] = min(get_settings().llm_timeout, options.get("timeout", 20), 20)
    try:
        llm = get_llm(options)
    except ConfigurationError:
        logger.warning("Configuration du modèle indisponible ; génération locale.")
        return None
    return llm if llm.is_generative else None


def _doc_dir(candidate_id: int | None, job_id: int | None) -> Path:
    base = Path(get_settings().documents_dir)
    return base / f"candidate_{candidate_id or 0}" / f"job_{job_id or 0}"


def _stamp() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text or "")[:40].strip("_") or "document"


def adapt_cv(profile: dict, offer: dict, match_result: dict | None, candidate_id: int | None,
             llm_overrides: dict | None, original_path: str | None = None, raw_text: str = "") -> dict:
    source = (profile.get("derived") or {}).get("uploaded_cv") or original_path
    if not source:
        raise ValidationError("Réimportez le CV original pour conserver sa mise en page.")
    from uuid import uuid4
    from smartjob_ai.documents.source_cv import adapt_source

    original = _safe_path(str(Path(get_settings().uploads_dir) / Path(source).name))
    candidate = profile.get("personal") or {}
    stem = "CV_" + _slug(candidate.get("full_name") or "candidat")
    target = _doc_dir(candidate_id, offer.get("id")) / uuid4().hex / (stem + original.suffix.lower())
    adapted, files = adapt_source(original, target, offer, raw_text or "", _llm(llm_overrides))
    adapted.update(candidate=candidate, source_upload=original.name)
    return {"adapted": adapted, "files": files}


def generate_letter(profile: dict, offer: dict, match_result: dict | None, candidate_id: int | None,
                    llm_overrides: dict | None, tone: str = "professionnel",
                    language: str | None = None, motivation: str | None = None) -> dict:
    letter = CoverLetterGenerator(_llm(llm_overrides)).generate(
        profile, offer, match_result, tone=tone, language=language, motivation=motivation)
    files = render_letter_files(letter, candidate_id, offer)
    return {"letter": letter, "files": files}


def render_letter_files(letter: dict, candidate_id: int | None, offer: dict) -> dict:
    folder = _doc_dir(candidate_id, offer.get("id"))
    name = f"Lettre_{_slug((letter.get('sender') or {}).get('full_name') or 'candidat')}_{_slug(offer.get('title'))}_{_stamp()}"
    return {
        "pdf": str(renderers.render_letter_pdf(letter, folder / f"{name}.pdf")),
        "docx": str(renderers.render_letter_docx(letter, folder / f"{name}.docx")),
    }


def render_cv_files(adapted: dict, candidate_id: int | None, offer: dict) -> dict:
    folder = _doc_dir(candidate_id, offer.get("id"))
    name = f"CV_{_slug((adapted.get('candidate') or {}).get('full_name') or 'candidat')}_{_slug(offer.get('title'))}_{_stamp()}"
    return {
        "pdf": str(renderers.render_cv_pdf(adapted, folder / f"{name}.pdf")),
        "docx": str(renderers.render_cv_docx(adapted, folder / f"{name}.docx")),
    }


def status(llm_overrides: dict | None = None) -> dict:
    from smartjob_ai.nlp import load_spacy

    settings = get_settings()
    try:
        llm = get_llm(llm_overrides or {})
        llm_info = {**llm.describe(), "ready": True}
    except Exception as exc:  # configuration incomplète : on l'affiche sans bloquer
        llm_info = {"provider": (llm_overrides or {}).get("provider") or settings.llm_provider, "ready": False,
                    "error": str(exc)}
    return {
        "spacy": {"fr": load_spacy("fr") is not None, "en": load_spacy("en") is not None},
        "ocr": {"enabled": settings.ocr_enabled, "available": ocr_available(), "languages": settings.ocr_languages},
        "semantic": semantic.status(),
        "llm": llm_info,
    }
