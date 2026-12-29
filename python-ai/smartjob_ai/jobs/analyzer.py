"""Analyse d'une offre : exigences, compétences obligatoires / appréciées, expérience,
niveau d'études et langues demandés."""
from __future__ import annotations

import re

from ..nlp import detect_language
from ..skills import get_taxonomy, normalize
from .models import JobOfferData

REQUIRED_HEADINGS = [
    "profil recherché", "profil recherche", "votre profil", "profil", "compétences requises", "competences requises",
    "requirements", "qualifications", "what you bring", "who you are", "you have", "must have", "must-have",
    "requis", "prérequis", "prerequis", "exigences", "ce que nous recherchons", "what we're looking for",
    "what we are looking for", "your profile", "skills", "compétences", "competences", "vous êtes", "vous avez",
    "about you", "minimum qualifications", "required skills",
]
NICE_HEADINGS = [
    "nice to have", "nice-to-have", "un plus", "serait un plus", "seraient un plus", "atouts", "bonus", "souhaité",
    "souhaitable", "apprécié", "appréciée", "appreciated", "preferred", "preferred qualifications", "pluses",
    "bonus points", "idéalement", "idealement",
]
MISSION_HEADINGS = ["missions", "vos missions", "responsabilités", "responsabilites", "responsibilities",
                    "what you'll do", "what you will do", "le poste", "description du poste", "your role", "rôle"]
REQ_LINE_HINTS = re.compile(
    r"\b(maîtrise|maitrise|connaissance|expérience|experience|requis|required|must|minimum|diplôme|diplome|"
    r"degree|bac\s*\+|master|years|ans|niveau|proficien|strong|solide|knowledge|familiar|compétence|skills?)\b",
    re.IGNORECASE,
)
NICE_INLINE = re.compile(r"(un plus|is a plus|apprécié|appréciée|appreciated|nice to have|bonus|souhaité|souhaitée|"
                         r"idéalement|ideally|preferred|optionnel|optional)",
                         re.IGNORECASE)
YEARS_RE = re.compile(
    r"(?:(?:au moins|minimum|min\.?|at least|\+)\s*)?(\d{1,2})\s*(?:\+|à\s*\d{1,2}|-\s*\d{1,2})?\s*"
    r"(?:\+\s*)?(?:ans|années|annees|years?|yrs)\b(?:\s*(?:d['’]|of\s+)?(?:expérience|experience))?",
    re.IGNORECASE,
)
# motifs appliqués au texte normalisé (minuscules, sans accents)
EDU_RE = [
    (r"\b(doctorat|ph\.?d|doctorate)\b", 8),
    (r"\b(bac\s*\+\s*5|master|msc|m2|diplome d'ingenieur|ecole d'ingenieur|engineering school|grande ecole|"
     r"mastere|master's degree)\b", 5),
    (r"\b(bac\s*\+\s*[34]|licence|bachelor|bsc|bachelor's degree)\b", 3),
    (r"\b(bac\s*\+\s*2|bts|dut)\b", 2),
]
LANG_REQ = {
    "Anglais": r"\b(anglais|english)\b",
    "Français": r"\b(français|french|francais)\b",
    "Allemand": r"\b(allemand|german|deutsch)\b",
    "Espagnol": r"\b(espagnol|spanish)\b",
    "Italien": r"\b(italien|italian)\b",
    "Arabe": r"\b(arabe|arabic)\b",
}
SENIORITY_RE = [
    (r"\b(stage|stagiaire|intern|internship|alternance|apprenti)", "Stage/Alternance"),
    (r"\b(junior|débutant|debutant|entry[- ]level|jeune diplômé|graduate)\b", "Junior"),
    (r"\b(senior|lead|principal|staff|expert|confirmé|confirme|head of)\b", "Senior"),
]


def _is_heading(line: str, headings: list[str]) -> bool:
    s = normalize(line.strip(" •:-–#*")).rstrip(" :")
    if not s or len(s) > 70:
        return False
    return any(s == normalize(h) or (s.startswith(normalize(h)) and len(s) - len(h) < 25) for h in headings)


def analyze_offer(offer: JobOfferData) -> JobOfferData:
    tax = get_taxonomy()
    text = f"{offer.title}\n{offer.description}"
    lines = [l.strip() for l in offer.description.splitlines() if l.strip()]
    mode = None
    required_lines, nice_lines, mission_lines = [], [], []
    for line in lines:
        if _is_heading(line, NICE_HEADINGS):
            mode = "nice"
            continue
        if _is_heading(line, REQUIRED_HEADINGS):
            mode = "req"
            continue
        if _is_heading(line, MISSION_HEADINGS):
            mode = "mission"
            continue
        clean = line.lstrip("•-*–· ").strip()
        if mode == "nice" or NICE_INLINE.search(clean):
            nice_lines.append(clean)
        elif mode == "req":
            required_lines.append(clean)
        elif mode == "mission":
            mission_lines.append(clean)
        elif REQ_LINE_HINTS.search(clean) and len(clean) < 300:
            required_lines.append(clean)

    all_skills = tax.extract(text, ("technical",))
    nice_skills = set(tax.extract("\n".join(nice_lines), ("technical",)))
    req_text = "\n".join(required_lines)
    req_skills = set(tax.extract(req_text, ("technical",)))
    title_skills = set(tax.extract(offer.title, ("technical",)))
    for tag in offer.tags:
        canon = tax.canonical(tag)
        if canon and tax.kind_of(canon) == "technical":
            all_skills[canon] = all_skills.get(canon, 0) + 1
    must = sorted((req_skills | title_skills) - (nice_skills - req_skills))
    if not must:  # pas de section identifiable : compétences les plus citées hors « un plus »
        must = [s for s, _ in sorted(all_skills.items(), key=lambda kv: -kv[1]) if s not in nice_skills][:12]
    nice = sorted(nice_skills - set(must))
    other = sorted(set(all_skills) - set(must) - set(nice))

    years = None
    for m in YEARS_RE.finditer(text):
        context = text[max(0, m.start() - 40): m.end() + 40].lower()
        if "exp" in context or "years" in context or "ans" in m.group(0).lower():
            val = int(m.group(1))
            if 0 < val <= 20:
                years = val if years is None else min(years, val)
    # niveau minimal exigé : « Bac+3 à Bac+5 » → 3 ; « Master (Bac+5) » → 5
    low = normalize(text)
    levels = [level for pattern, level in EDU_RE if re.search(pattern, low)]
    edu = min(levels) if levels else None
    languages = [lang for lang, pat in LANG_REQ.items()
                 if re.search(pat, text, re.IGNORECASE) and re.search(
                     r"(courant|fluent|bilingue|bilingual|maîtrise|proficien|niveau|level|professional|professionnel|langue|required|"
                     r"requis|parlé|written|spoken|écrit|oral|toeic|b2|c1)", text, re.IGNORECASE)]
    seniority = None
    for pattern, label in SENIORITY_RE:
        if re.search(pattern, normalize(offer.title + " " + (offer.contract_type or ""))):
            seniority = label
            break
    if seniority is None and years is not None:
        seniority = "Junior" if years <= 2 else "Confirmé" if years <= 5 else "Senior"

    offer.skills = list(dict.fromkeys(must + nice + other))
    offer.requirements = list(dict.fromkeys(required_lines))[:25]
    offer.analysis = {
        "language": detect_language(text),
        "required_skills": must,
        "nice_to_have_skills": nice,
        "other_skills": other,
        "soft_skills": sorted(tax.extract(text, ("soft",))),
        "required_years": years,
        "required_education_level": edu,
        "required_languages": languages,
        "seniority": seniority,
        "missions": mission_lines[:15],
    }
    return offer
