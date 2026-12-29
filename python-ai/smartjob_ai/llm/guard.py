"""Garde-fou anti-invention : vérifie qu'un texte généré ne mentionne aucune
compétence, diplôme ou certification absent du profil source."""
from __future__ import annotations

import re

from ..skills import get_taxonomy, normalize

DEGREE_WORDS = re.compile(r"\b(doctorat|phd|ph\.d|mba|master|licence|bachelor|diplôme d'ingénieur|bts|dut)\b", re.I)
# Propositions exprimant une volonté d'apprendre : les compétences citées ensuite ne sont
# pas revendiquées. Seule la proposition qui suit la formule est exclue du contrôle.
LEARNING_CLAUSE = re.compile(
    r"(monter en compétences?|me former|me perfectionner|approfondir mes connaissances|progresser|"
    r"develop my skills|keen to learn|eager to learn|learn more about|grow my skills)"
    r"\s+(?:sur|à|en|in|on|about)?\s*[^.;!?]*", re.IGNORECASE)
CERT_WORDS = re.compile(r"\b(certifi\w+|aws certified|pmp|toeic|toefl|ielts|scrum master certified)\b", re.I)


def check_grounding(generated: str, profile: dict, offer: dict | None = None) -> dict:
    """Retourne {"ok": bool, "unsupported_skills": [...], "unsupported_degrees": [...]}.

    Une compétence citée dans le texte doit figurer dans le profil (compétence
    déclarée ou induite). Les compétences de l'offre peuvent être citées seulement
    si le candidat les possède : on n'autorise pas « je maîtrise Kubernetes » si
    Kubernetes n'est pas dans le CV."""
    tax = get_taxonomy()
    from ..cv.parser import flat_skills, profile_text

    cand_skills = tax.expand(flat_skills(profile))
    cand_text = normalize(profile_text(profile) + " " + str(profile.get("education", "")) + " "
                          + " ".join(profile.get("certifications", [])))
    claimed_text = LEARNING_CLAUSE.sub(" ", generated)
    if offer:
        # Les reprises textuelles de l'offre (intitulé, missions citées) ne sont pas des revendications
        quotes = [offer.get("title") or ""] + [
            l.strip(" •-*–·").rstrip(".") for l in (offer.get("description") or "").splitlines()]
        for q in sorted({q for q in quotes if len(q) >= 12}, key=len, reverse=True):
            claimed_text = re.sub(re.escape(q), " ", claimed_text, flags=re.IGNORECASE)
    mentioned = set(tax.extract(claimed_text, ("technical",)))
    unsupported = sorted(s for s in mentioned if s not in cand_skills and normalize(s) not in cand_text)
    degrees = {m.group(0).lower() for m in DEGREE_WORDS.finditer(generated)}
    unsupported_degrees = sorted(d for d in degrees if normalize(d) not in cand_text)
    certs = {m.group(0).lower() for m in CERT_WORDS.finditer(generated)}
    unsupported_certs = sorted(c for c in certs if normalize(c) not in cand_text and not c.startswith("certifi"))
    # « certification » générique : refusée si le profil n'en déclare aucune
    if any(c.startswith("certifi") for c in certs) and not profile.get("certifications"):
        unsupported_certs.append("certification")
    return {
        "ok": not unsupported and not unsupported_degrees and not unsupported_certs,
        "unsupported_skills": unsupported,
        "unsupported_degrees": unsupported_degrees,
        "unsupported_certifications": unsupported_certs,
    }
