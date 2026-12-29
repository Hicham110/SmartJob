"""Matching hybride CV ↔ offres et score de compatibilité sur 100.

Composantes (poids par défaut, modifiables) :

=================  =====  ===========================================================
skills             0.40   couverture des compétences obligatoires (85 %) et appréciées
                          (15 %), compétences induites incluses (Django ⇒ Python)
text               0.25   TF-IDF mots (1-2 grammes) + similarité cosinus (50 %)
                          et composante sémantique : embeddings ou TF-IDF caractères (50 %)
experience         0.15   années exigées vs expérience du candidat (stages à 50 %)
education          0.10   niveau d'études exigé vs niveau du candidat
languages          0.05   langues exigées (niveau ≥ B2) présentes dans le CV
preferences        0.05   adéquation ville / télétravail / contrat avec les critères
=================  =====  ===========================================================
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..cv.parser import flat_skills, profile_text
from ..dates import Period, merge_months
from ..jobs.geography import PRIORITIES
from ..jobs.models import contract_matches
from ..skills import get_taxonomy, normalize
from . import semantic

logger = logging.getLogger(__name__)

DEFAULT_WEIGHTS = {"skills": 0.40, "text": 0.25, "experience": 0.15, "education": 0.10,
                   "languages": 0.05, "preferences": 0.05}

_STOP = {
    # français
    "au", "aux", "avec", "ce", "ces", "dans", "de", "des", "du", "elle", "en", "et", "eux", "il", "je", "la", "le",
    "les", "leur", "lui", "ma", "mais", "me", "même", "mes", "moi", "mon", "ne", "nos", "notre", "nous", "on", "ou",
    "par", "pas", "pour", "qu", "que", "qui", "sa", "se", "ses", "son", "sur", "ta", "te", "tes", "toi", "ton", "tu",
    "un", "une", "vos", "votre", "vous", "est", "sont", "être", "avoir", "été", "plus", "très", "tout", "tous",
    "ainsi", "afin", "chez", "cette", "cet", "entre", "h", "f", "hf", "poste", "profil", "mission", "missions",
    # anglais
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "is", "it", "its", "of",
    "on", "or", "that", "the", "their", "this", "to", "was", "we", "were", "will", "with", "you", "your", "our",
    "us", "they", "all", "can", "who", "what", "role", "job",
}
STOP_WORDS = sorted({normalize(w) for w in _STOP})
LEVEL_ORDER = {"Langue maternelle": 6, "Bilingue (C2)": 6, "Courant (C1)": 5, "Avancé (B2)": 4,
               "Intermédiaire (B1)": 3, "Notions (A1-A2)": 1, None: 3}


def _label(score: float) -> str:
    if score >= 75:
        return "Excellente compatibilité"
    if score >= 60:
        return "Bonne compatibilité"
    if score >= 45:
        return "Compatibilité moyenne"
    return "Compatibilité faible"


@dataclass
class CandidateFeatures:
    skills: set[str]
    raw_skills: list[str]
    text: str
    experience_years: float
    education_level: int | None
    languages: dict[str, int]
    is_student: bool
    preferences: dict = field(default_factory=dict)


def candidate_features(profile: dict, preferences: dict | None = None) -> CandidateFeatures:
    tax = get_taxonomy()
    raw = flat_skills(profile)
    for other in profile.get("skills", {}).get("declared_other", []):
        canon = tax.canonical(other)
        if canon:
            raw.append(canon)
    expanded = tax.expand(raw)
    months_full, months_intern = [], []
    for e in profile.get("experiences", []):
        if not e.get("start"):
            continue
        from datetime import date

        p = Period(date.fromisoformat(e["start"]), date.fromisoformat(e["end"]) if e.get("end") else None,
                   e.get("current", False), "")
        (months_intern if e.get("type") == "internship" else months_full).append(p)
    years = (merge_months(months_full) + 0.5 * merge_months(months_intern)) / 12
    derived = profile.get("derived", {})
    langs = {l["language"]: LEVEL_ORDER.get(l.get("level"), 3) for l in profile.get("languages", [])}
    if derived.get("language") == "fr":
        langs.setdefault("Français", 6)
    is_student = any(ed.get("current") for ed in profile.get("education", [])) or \
        derived.get("seniority") == "Étudiant / jeune diplômé"
    return CandidateFeatures(expanded, raw, profile_text(profile), round(years, 2), derived.get("education_level"),
                             langs, is_student, preferences or {})


class HybridMatcher:
    def __init__(self, weights: dict | None = None):
        self.weights = {**DEFAULT_WEIGHTS, **(weights or {})}
        total = sum(self.weights.values())
        self.weights = {k: v / total for k, v in self.weights.items()}

    # ---------------------------------------------------------------- composantes
    @staticmethod
    def _skills_component(cand: CandidateFeatures, offer: dict) -> tuple[float, dict]:
        analysis = offer.get("analysis") or {}
        required = list(analysis.get("required_skills") or [])
        nice = list(analysis.get("nice_to_have_skills") or [])
        if not required:
            required = [s for s in offer.get("skills", []) if s not in nice][:10]
        matched_req = [s for s in required if s in cand.skills]
        matched_nice = [s for s in nice if s in cand.skills]
        missing_req = [s for s in required if s not in cand.skills]
        missing_nice = [s for s in nice if s not in cand.skills]
        req_cov = len(matched_req) / len(required) if required else None
        nice_cov = len(matched_nice) / len(nice) if nice else None
        if req_cov is None:
            # aucune compétence technique exigée identifiable : score prudent
            score = 0.4 + 0.6 * nice_cov if nice_cov is not None else 0.4
        else:
            score = req_cov if nice_cov is None else 0.85 * req_cov + 0.15 * nice_cov
        return score, {
            "matched": matched_req + matched_nice,
            "matched_required": matched_req,
            "matched_optional": matched_nice,
            "missing_required": missing_req,
            "missing_optional": missing_nice,
            "coverage_required": round(req_cov, 3) if req_cov is not None else None,
            "coverage_optional": round(nice_cov, 3) if nice_cov is not None else None,
        }

    @staticmethod
    def _experience_component(cand: CandidateFeatures, offer: dict) -> tuple[float, dict]:
        analysis = offer.get("analysis") or {}
        required = analysis.get("required_years")
        seniority = analysis.get("seniority")
        contract = offer.get("contract_type")
        years = cand.experience_years
        if seniority == "Stage/Alternance" or contract in ("Stage", "Alternance"):
            score = 1.0 if cand.is_student or years < 3 else 0.7
        elif required:
            score = 1.0 if years >= required else max(0.1, years / required)
        elif seniority == "Senior":
            score = min(1.0, years / 5) if years < 5 else 1.0
        elif seniority == "Junior":
            score = 1.0
        else:
            score = 0.85 if years < 1 else 1.0
        return score, {"required_years": required, "candidate_years": years, "seniority": seniority}

    @staticmethod
    def _education_component(cand: CandidateFeatures, offer: dict) -> tuple[float, dict]:
        required = (offer.get("analysis") or {}).get("required_education_level")
        level = cand.education_level
        if required is None:
            score = 1.0
        elif level is None:
            score = 0.5
        elif level >= required:
            score = 1.0
        elif required - level <= 2:
            score = 0.55
        else:
            score = 0.2
        return score, {"required_level": required, "candidate_level": level}

    @staticmethod
    def _language_component(cand: CandidateFeatures, offer: dict) -> tuple[float, dict]:
        required = (offer.get("analysis") or {}).get("required_languages") or []
        if not required:
            return 1.0, {"required": [], "missing": []}
        ok, missing = [], []
        for lang in required:
            level = cand.languages.get(lang)
            if level is not None and level >= 4:
                ok.append(lang)
            elif level is not None:
                ok.append(lang)  # niveau déclaré mais inférieur à B2 : demi-point
                missing.append(f"{lang} (niveau à renforcer)")
            else:
                missing.append(lang)
        score = sum(1.0 if cand.languages.get(l, 0) >= 4 else 0.5 if l in cand.languages else 0 for l in required)
        return score / len(required), {"required": required, "missing": missing}

    @staticmethod
    def _preferences_component(cand: CandidateFeatures, offer: dict) -> tuple[float, dict]:
        prefs = cand.preferences or {}
        cities = [normalize(c) for c in prefs.get("cities") or []]
        contracts = prefs.get("contract_types") or []
        checks, details = [], {}
        if cities:
            loc = normalize(" ".join(x for x in (offer.get("location"), offer.get("city")) if x))
            city_ok = any(c in loc for c in cities) or bool(offer.get("remote"))
            checks.append(1.0 if city_ok else 0.3)
            details["location_ok"] = city_ok
        if contracts:
            c_ok = contract_matches(offer.get("contract_type"), contracts)
            checks.append(1.0 if c_ok else 0.3)
            details["contract_ok"] = c_ok
        if prefs.get("remote_only"):
            checks.append(1.0 if offer.get("remote") else 0.2)
            details["remote_ok"] = bool(offer.get("remote"))
        return (sum(checks) / len(checks) if checks else 1.0), details

    # ---------------------------------------------------------------- texte
    @staticmethod
    def _offer_text(offer: dict) -> str:
        return "\n".join([offer.get("title", ""), offer.get("title", ""), offer.get("description", ""),
                          " ".join(offer.get("skills", []))])

    def _text_scores(self, cand: CandidateFeatures, offers: list[dict]) -> tuple[np.ndarray, np.ndarray, str]:
        docs = [self._offer_text(o) for o in offers]
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, strip_accents="unicode", lowercase=True,
                              stop_words=STOP_WORDS, token_pattern=r"(?u)\b[\w+#.]{2,}\b", min_df=1)
        matrix = vec.fit_transform([cand.text] + docs)
        raw = cosine_similarity(matrix[0], matrix[1:]).ravel()
        tfidf = np.clip(raw / 0.30, 0, 1)  # cosinus TF-IDF ≈ 0.30 : textes très proches
        sem, method = semantic.similarities(cand.text, docs)
        return tfidf, sem, method

    CORE = ("skills", "text")

    def _aggregate(self, components: dict[str, float]) -> tuple[float, float]:
        """Score final = cœur (compétences + texte) + contexte × facteur de pertinence.

        Le facteur de pertinence (0,3 → 1) évite qu'une offre hors domaine obtienne
        des points « gratuits » grâce à l'expérience, au diplôme ou aux langues."""
        w = self.weights
        core_w = sum(w[k] for k in self.CORE)
        core = sum(w[k] * components[k] for k in self.CORE)
        relevance = float(np.clip((core / core_w) / 0.6, 0.3, 1.0)) if core_w else 1.0
        context = sum(w[k] * v for k, v in components.items() if k not in self.CORE)
        return round(100 * (core + context * relevance), 1), relevance

    # ---------------------------------------------------------------- API
    def match(self, profile: dict, offers: list[dict], preferences: dict | None = None) -> list[dict]:
        if not offers:
            return []
        cand = candidate_features(profile, preferences)
        tfidf, sem, method = self._text_scores(cand, offers)
        results = []
        for i, offer in enumerate(offers):
            s_skills, d_skills = self._skills_component(cand, offer)
            s_exp, d_exp = self._experience_component(cand, offer)
            s_edu, d_edu = self._education_component(cand, offer)
            s_lang, d_lang = self._language_component(cand, offer)
            s_pref, d_pref = self._preferences_component(cand, offer)
            s_text = 0.5 * float(tfidf[i]) + 0.5 * float(sem[i])
            components = {"skills": s_skills, "text": s_text, "experience": s_exp, "education": s_edu,
                          "languages": s_lang, "preferences": s_pref}
            score, relevance = self._aggregate(components)
            breakdown = {
                "components": {k: round(100 * v, 1) for k, v in components.items()},
                "weights": {k: round(v, 3) for k, v in self.weights.items()},
                "text": {"tfidf_cosine": round(float(tfidf[i]), 3), "semantic": round(float(sem[i]), 3),
                         "semantic_method": method},
                "skills": d_skills, "experience": d_exp, "education": d_edu, "languages": d_lang,
                "preferences": d_pref, "label": _label(score), "relevance_factor": round(relevance, 3),
            }
            results.append({
                "geographic_priority": PRIORITIES.get((offer.get("analysis") or {}).get("geographic_fit"), 2),
                "job_id": offer.get("id"),
                "fingerprint": offer.get("fingerprint"),
                "title": offer.get("title"),
                "company": offer.get("company"),
                "score": score,
                "label": _label(score),
                "matched_skills": d_skills.get("matched", []),
                "missing_skills": d_skills.get("missing_required", []),
                "missing_optional_skills": d_skills.get("missing_optional", []),
                "breakdown": breakdown,
                "explanation": self.explain(score, breakdown, offer),
            })
        results.sort(key=lambda r: r["score"], reverse=True)
        for rank, r in enumerate(results, 1):
            r["rank"] = rank
        return results

    # ---------------------------------------------------------------- explication
    @staticmethod
    def explain(score: float, b: dict, offer: dict) -> str:
        sk, ex, ed, la = b["skills"], b["experience"], b["education"], b["languages"]
        comp = b["components"]
        strengths, gaps = [], []
        req_ok = sk.get("matched_required", [])
        req_total = len(req_ok) + len(sk.get("missing_required", []))
        if req_total:
            sentence = f"{len(req_ok)}/{req_total} compétences requises maîtrisées"
            if req_ok:
                sentence += f" ({', '.join(req_ok[:6])}{'…' if len(req_ok) > 6 else ''})"
            (strengths if len(req_ok) >= req_total / 2 else gaps).append(sentence)
        if sk.get("matched_optional"):
            strengths.append(f"atouts appréciés : {', '.join(sk['matched_optional'][:4])}")
        if sk.get("missing_required"):
            gaps.append(f"compétences requises absentes du CV : {', '.join(sk['missing_required'][:6])}")
        if sk.get("missing_optional"):
            gaps.append(f"« plus » non couverts : {', '.join(sk['missing_optional'][:4])}")
        if ex.get("required_years"):
            yrs = f"{ex['candidate_years']:.1f}".replace(".", ",")
            msg = f"expérience pondérée : {yrs} an(s) (stages comptés à 50 %) pour {ex['required_years']} demandé(s)"
            (strengths if comp["experience"] >= 100 else gaps).append(msg)
        elif ex.get("seniority") == "Stage/Alternance":
            strengths.append("offre de stage/alternance adaptée à un profil en formation")
        elif ex.get("seniority") == "Senior" and comp["experience"] < 100:
            gaps.append("poste senior : expérience du profil inférieure aux attentes")
        if ed.get("required_level") is not None:
            if comp["education"] >= 100:
                strengths.append(f"niveau d'études conforme (Bac+{ed['required_level']} demandé)")
            else:
                gaps.append(f"niveau d'études demandé : Bac+{ed['required_level']}")
        if la.get("missing"):
            gaps.append(f"langues : {', '.join(la['missing'])}")
        elif la.get("required"):
            strengths.append(f"langues demandées maîtrisées ({', '.join(la['required'])})")
        text = b["text"]
        sim = comp["text"]
        if sim >= 60:
            strengths.append("forte proximité entre le contenu du CV et la description du poste")
        elif sim < 30:
            gaps.append("vocabulaire du CV éloigné de la description du poste")
        lines = [f"{score:.0f}/100 — {b['label']} pour « {offer.get('title')} »"
                 f"{' chez ' + offer['company'] if offer.get('company') else ''}."]
        if strengths:
            lines.append("Points forts : " + " ; ".join(strengths) + ".")
        if gaps:
            lines.append("Points d'attention : " + " ; ".join(gaps) + ".")
        lines.append(f"(Similarité textuelle : TF-IDF {text['tfidf_cosine']:.2f}, "
                     f"sémantique {text['semantic']:.2f} via {text['semantic_method']}.)")
        return "\n".join(re.sub(r"\s+", " ", l) for l in lines)
