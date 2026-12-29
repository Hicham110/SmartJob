"""Génération de lettres de motivation personnalisées (FR/EN).

* Avec un LLM configuré : rédaction générative à partir d'un dossier de faits
  (profil, offre, compétences communes et manquantes), puis contrôle par le
  garde-fou anti-invention. En cas d'échec, repli automatique sur les règles.
* Sans LLM (fournisseur ``template``) : rédaction structurée à base de règles,
  exclusivement à partir des informations du CV et de l'offre.

La lettre est retournée sous forme structurée (objet, paragraphes, formule de
politesse…) pour permettre son édition puis son export PDF/DOCX.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date

from smartjob_config.exceptions import SmartJobError

from ..llm import check_grounding
from ..llm.providers import LLMProvider
from ..skills import get_taxonomy

logger = logging.getLogger(__name__)

MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]


def _lower_first(text: str) -> str:
    text = text.strip().rstrip(".")
    if len(text) > 1 and text[0].isupper() and not text[1].isupper():
        return text[0].lower() + text[1:]
    return text


def _join(items: list[str], lang: str) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    word = " et " if lang == "fr" else " and "
    return ", ".join(items[:-1]) + word + items[-1]


def _company_label(offer: dict, lang: str) -> str:
    company = (offer.get("company") or "").strip()
    company = re.sub(r"\s*\((démo|demo)\)\s*$", "", company, flags=re.I)
    return company or ("votre entreprise" if lang == "fr" else "your company")


class CoverLetterGenerator:
    def __init__(self, llm: LLMProvider | None = None):
        self.llm = llm
        self.tax = get_taxonomy()

    # --------------------------------------------------------------- faits
    def _facts(self, profile: dict, offer: dict, match: dict | None) -> dict:
        a = offer.get("analysis") or {}
        cand = self.tax.expand([s["name"] if isinstance(s, dict) else s
                                for s in profile.get("skills", {}).get("technical", [])])
        explicit = {s["name"] if isinstance(s, dict) else s for s in profile.get("skills", {}).get("technical", [])}
        req = a.get("required_skills", [])
        matched = [s for s in req + a.get("nice_to_have_skills", []) if s in cand and s in explicit]
        missing = [s for s in req if s not in cand]
        offer_skills = set(req) | set(a.get("nice_to_have_skills", []))
        exps = sorted(profile.get("experiences", []),
                      key=lambda e: -len(set(e.get("skills", [])) & offer_skills))
        projects = sorted(profile.get("projects", []),
                          key=lambda p: -len(set(p.get("technologies", [])) & offer_skills))
        return {
            "matched": matched, "missing": missing, "experiences": exps[:2],
            "project": projects[0] if projects and set(projects[0].get("technologies", [])) & offer_skills else None,
            "education": next((e for e in profile.get("education", []) if e.get("degree")), None),
            "soft": [s for s in profile.get("skills", {}).get("soft", [])][:3],
            "missions": a.get("missions", [])[:3],
        }

    # --------------------------------------------------------------- règles
    def _rule_letter(self, profile: dict, offer: dict, facts: dict, lang: str, motivation: str | None) -> dict:
        title = offer.get("title", "").strip()
        company = _company_label(offer, lang)
        edu = facts["education"]
        exps = facts["experiences"]
        paragraphs = []
        if lang == "en":
            situation = (f"Currently enrolled in {edu['degree']}" if edu and edu.get("current")
                         else profile.get("headline") or "Motivated professional")
            p1 = f"{situation}, I am writing to apply for the {title} position at {company}."
            if facts["missions"]:
                p1 += f" The opportunity to {_lower_first(facts['missions'][0])} particularly caught my attention."
            if motivation:
                p1 += f" {motivation.strip()}"
            paragraphs.append(p1)
            if exps:
                e = exps[0]
                p2 = f"As {e.get('title')}{' at ' + e['organization'] if e.get('organization') else ''}, "
                bullets = [_lower_first(b) for b in e.get("bullets", [])[:2]]
                p2 += f"my work included: {'; '.join(bullets)}." if bullets else "I gained hands-on experience."
                if len(exps) > 1 and exps[1].get("title"):
                    p2 += (f" Previously, as {exps[1]['title']}"
                           f"{' at ' + exps[1]['organization'] if exps[1].get('organization') else ''}, "
                           f"I strengthened my skills in {_join(exps[1].get('skills', [])[:3], lang) or 'my field'}.")
                paragraphs.append(p2)
            p3 = ""
            if facts["matched"]:
                p3 = f"My command of {_join(facts['matched'][:6], lang)} matches the requirements of the role."
            if facts["project"]:
                p = facts["project"]
                p3 += f" I also led the project “{p['name']}” ({_join(p.get('technologies', [])[:4], lang)})."
            if edu:
                p3 += f" My studies ({edu['degree']}{', ' + edu['institution'] if edu.get('institution') else ''}) " \
                      f"have given me a solid foundation for this position."
            if p3:
                paragraphs.append(p3.strip())
            p4 = ""
            if facts["soft"]:
                p4 = f"I would bring {_join([s.lower() for s in facts['soft']], lang)} to your team."
            if facts["missing"]:
                p4 += f" I am also keen to develop my skills in {_join(facts['missing'][:2], lang)}."
            if p4:
                paragraphs.append(p4.strip())
            paragraphs.append("I would welcome the opportunity to discuss my application with you in an interview.")
            return {
                "language": "en",
                "subject": f"Application for the {title} position",
                "salutation": "Dear Hiring Manager,",
                "paragraphs": paragraphs,
                "closing": "Yours sincerely,",
                "place_date": date.today().strftime("%B %d, %Y"),
            }
        # Français
        if edu and edu.get("current"):
            situation = f"Actuellement en formation ({edu['degree']})"
        elif profile.get("headline"):
            situation = f"Fort·e d'un profil de {profile['headline'].split('—')[0].strip()}"
        else:
            situation = "Vivement intéressé·e par votre offre"
        p1 = f"{situation}, je vous adresse ma candidature au poste de {title} au sein de {company}."
        if facts["missions"]:
            p1 += f" La mission consistant à {_lower_first(facts['missions'][0])} a particulièrement retenu " \
                  f"mon attention."
        if motivation:
            p1 += f" {motivation.strip()}"
        paragraphs.append(p1)
        if exps:
            e = exps[0]
            role = f"En tant que {e.get('title')}{' chez ' + e['organization'] if e.get('organization') else ''}"
            bullets = [_lower_first(b) for b in e.get("bullets", [])[:2]]
            p2 = f"{role}, mes réalisations ont notamment porté sur : {' ; '.join(bullets)}." if bullets \
                else f"{role}, j'ai acquis une expérience concrète du métier."
            if len(exps) > 1 and exps[1].get("title"):
                sk = _join(exps[1].get("skills", [])[:3], lang)
                p2 += (f" Auparavant, mon expérience de {exps[1]['title']}"
                       f"{' chez ' + exps[1]['organization'] if exps[1].get('organization') else ''} "
                       f"m'a permis de consolider mes compétences{' en ' + sk if sk else ''}.")
            paragraphs.append(p2)
        p3 = ""
        if facts["matched"]:
            p3 = f"Ma maîtrise de {_join(facts['matched'][:6], lang)} correspond aux compétences attendues pour ce poste."
        if facts["project"]:
            p = facts["project"]
            techs = _join(p.get("technologies", [])[:4], lang)
            p3 += f" J'ai également mené le projet « {p['name']} »{' (' + techs + ')' if techs else ''}."
        if edu:
            p3 += f" Ma formation ({edu['degree']}{', ' + edu['institution'] if edu.get('institution') else ''}) " \
                  f"m'apporte des bases solides pour réussir dans cette fonction."
        if p3:
            paragraphs.append(p3.strip())
        p4 = ""
        if facts["soft"]:
            p4 = f"{_join(facts['soft'], lang).capitalize()} sont des qualités que je mettrai au service de vos équipes."
        if facts["missing"]:
            p4 += f" J'ai par ailleurs à cœur de monter en compétence sur {_join(facts['missing'][:2], lang)}."
        if p4:
            paragraphs.append(p4.strip())
        paragraphs.append("Je me tiens à votre disposition pour un entretien afin de vous présenter plus en détail "
                          "ma motivation.")
        today = date.today()
        city = (profile.get("personal") or {}).get("location") or ""
        return {
            "language": "fr",
            "subject": f"Objet : candidature au poste de {title}",
            "salutation": "Madame, Monsieur,",
            "paragraphs": paragraphs,
            "closing": "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées.",
            "place_date": f"{city.split(',')[0] + ', le ' if city else 'Le '}{today.day} {MONTHS_FR[today.month - 1]} "
                          f"{today.year}",
        }

    # ----------------------------------------------------------------- LLM
    def _llm_letter(self, profile: dict, offer: dict, facts: dict, lang: str, tone: str,
                    motivation: str | None) -> dict:
        dossier = {
            "candidat": {
                "nom": (profile.get("personal") or {}).get("full_name"),
                "titre": profile.get("headline"),
                "resume": profile.get("summary"),
                "competences": [s["name"] if isinstance(s, dict) else s
                                for s in profile.get("skills", {}).get("technical", [])],
                "qualites": profile.get("skills", {}).get("soft", []),
                "experiences": [{k: e.get(k) for k in ("title", "organization", "period_raw", "bullets")}
                                for e in facts["experiences"]],
                "formation": facts["education"],
                "projet": facts["project"],
            },
            "offre": {"intitule": offer.get("title"), "entreprise": _company_label(offer, lang),
                      "missions": facts["missions"], "description": (offer.get("description") or "")[:2500]},
            "competences_communes": facts["matched"],
            "competences_manquantes": facts["missing"],
            "motivation_personnelle": motivation,
        }
        system = (
            "Tu rédiges des lettres de motivation professionnelles et naturelles. Règle absolue : n'utilise QUE "
            "les faits du dossier. N'invente aucune compétence, expérience, diplôme, certification, chiffre ni "
            "anecdote. Les compétences manquantes ne doivent jamais être présentées comme maîtrisées "
            "(tu peux exprimer une volonté de progresser). Réponds uniquement en JSON valide."
        )
        prompt = (
            f"Langue : {'anglais' if lang == 'en' else 'français'}. Ton : {tone}. 250 à 380 mots.\n"
            'Format : {"subject": "...", "salutation": "...", "paragraphs": ["...", "..."], "closing": "..."}\n'
            f"Dossier :\n{json.dumps(dossier, ensure_ascii=False, default=str)}"
        )
        raw = self.llm.generate(system, prompt, max_tokens=1800)
        payload = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        paragraphs = [p.strip() for p in payload.get("paragraphs", []) if isinstance(p, str) and p.strip()]
        if len(paragraphs) < 2:
            raise ValueError("lettre trop courte")
        return {
            "language": lang,
            "subject": payload.get("subject") or f"Candidature : {offer.get('title')}",
            "salutation": payload.get("salutation") or ("Madame, Monsieur," if lang == "fr" else "Dear Hiring Manager,"),
            "paragraphs": paragraphs,
            "closing": payload.get("closing", ""),
        }

    # ----------------------------------------------------------------- API
    def generate(self, profile: dict, offer: dict, match: dict | None = None, *, tone: str = "professionnel",
                 language: str | None = None, motivation: str | None = None) -> dict:
        cv_lang = profile.get("derived", {}).get("language", "fr")
        offer_lang = (offer.get("analysis") or {}).get("language") or cv_lang
        generative = self.llm is not None and self.llm.is_generative
        # Sans LLM, la lettre est rédigée dans la langue du CV : les faits ne sont pas traduits.
        lang = language or (offer_lang if generative else cv_lang)
        facts = self._facts(profile, offer, match)
        letter = None
        notes = []
        generator = "rules"
        if self.llm is not None and self.llm.is_generative:
            try:
                candidate = self._llm_letter(profile, offer, facts, lang, tone, motivation)
                body = " ".join(candidate["paragraphs"])
                guard = check_grounding(body, profile, offer)
                if guard["ok"]:
                    letter = candidate
                    generator = f"llm:{self.llm.name}:{self.llm.model}"
                else:
                    notes.append(f"Lettre LLM rejetée par le garde-fou : {guard}")
            except (SmartJobError, ValueError, KeyError, TypeError) as exc:
                notes.append(f"Génération LLM impossible ({exc}) : repli sur la rédaction à base de règles")
                logger.warning("Lettre LLM impossible : %s", exc)
        if letter is None:
            letter = self._rule_letter(profile, offer, facts, lang, motivation)
        personal = profile.get("personal") or {}
        letter.setdefault("place_date", self._rule_letter(profile, offer, facts, lang, None)["place_date"])
        letter.update({
            "sender": {k: personal.get(k) for k in ("full_name", "email", "phone", "location")},
            "recipient": {"company": _company_label(offer, lang), "location": offer.get("location")},
            "signature": personal.get("full_name") or "",
            "target": {"job_id": offer.get("id"), "title": offer.get("title"), "company": offer.get("company")},
            "generator": generator,
            "notes": notes,
            "matched_skills": facts["matched"],
            "missing_skills": facts["missing"],
        })
        letter["text"] = letter_to_text(letter)
        letter["grounding"] = check_grounding(" ".join(letter["paragraphs"]), profile, offer)
        return letter


def letter_to_text(letter: dict) -> str:
    parts = [letter.get("subject", ""), "", letter.get("salutation", ""), ""]
    for p in letter.get("paragraphs", []):
        parts += [p, ""]
    parts += [letter.get("closing", ""), "", letter.get("signature", "")]
    return "\n".join(parts).strip()


def text_to_letter(text: str, base: dict) -> dict:
    """Reconstruit la structure d'une lettre éditée librement par l'utilisateur."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    letter = dict(base)
    if not blocks:
        return letter
    if blocks[0].lower().startswith(("objet", "subject", "application", "candidature")):
        letter["subject"] = blocks.pop(0)
    if blocks and len(blocks[0]) < 60 and blocks[0].endswith(","):
        letter["salutation"] = blocks.pop(0)
    signature = base.get("signature", "")
    if blocks and signature and blocks[-1] == signature:
        blocks.pop()
    if blocks and re.search(r"(salutations|agréer|sincerely|regards|cordialement)", blocks[-1], re.I):
        letter["closing"] = blocks.pop()
    letter["paragraphs"] = blocks
    letter["text"] = letter_to_text(letter)
    return letter
