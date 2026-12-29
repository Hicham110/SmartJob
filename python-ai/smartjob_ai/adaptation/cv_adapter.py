"""Adaptation d'un CV à une offre — sans jamais inventer de contenu.

Étapes :
1. pertinence de chaque expérience / projet vis-à-vis de l'offre (compétences
   communes pondérées + similarité TF-IDF) ;
2. expériences et projets conservés, puces réordonnées par pertinence ;
3. compétences regroupées par catégorie, celles demandées par l'offre en tête ;
4. résumé professionnel ciblé construit uniquement à partir des faits du CV ;
5. reformulation (typographie, ponctuation) et, si un LLM est configuré,
   reformulation générative contrôlée par le garde-fou anti-invention ;
6. ordre des sections adapté au type de poste (stage → formation d'abord).
"""
from __future__ import annotations

import json
import logging
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from smartjob_config.exceptions import SmartJobError

from ..cv.parser import flat_skills
from ..llm import check_grounding
from ..llm.providers import LLMProvider
from ..skills import get_taxonomy, normalize

logger = logging.getLogger(__name__)

MAX_SKILLS = 28


def polish_sentence(text: str) -> str:
    """Améliorations de forme sûres : espaces, majuscule initiale, ponctuation finale,
    typographie française (espace avant « : »), suppression des puces résiduelles."""
    t = re.sub(r"\s+", " ", text or "").strip(" •-–*·")
    if not t:
        return t
    t = t[0].upper() + t[1:]
    t = re.sub(r"\s*:(?=\s|$)\s*", " : ", t)
    t = re.sub(r"\s+([,.;])", r"\1", t)
    t = re.sub(r"\(\s+", "(", t)
    t = re.sub(r"\s+\)", ")", t)
    if t[-1] not in ".!?…)":
        t += "."
    return t


def _offer_skill_weights(offer: dict) -> dict[str, float]:
    a = offer.get("analysis") or {}
    weights = {s: 1.0 for s in offer.get("skills", [])}
    for s in a.get("nice_to_have_skills", []):
        weights[s] = 1.5
    for s in a.get("required_skills", []):
        weights[s] = 3.0
    return weights


class CVAdapter:
    def __init__(self, llm: LLMProvider | None = None):
        self.llm = llm
        self.tax = get_taxonomy()

    # ------------------------------------------------------------ pertinence
    def _relevance(self, items: list[str], offer_text: str, item_skills: list[list[str]],
                   weights: dict[str, float]) -> list[float]:
        if not items:
            return []
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, strip_accents="unicode")
        try:
            m = vec.fit_transform([offer_text] + items)
            sims = cosine_similarity(m[0], m[1:]).ravel()
        except ValueError:  # vocabulaire vide
            sims = [0.0] * len(items)
        total_w = sum(weights.values()) or 1.0
        scores = []
        for sim, skills in zip(sims, item_skills):
            expanded = self.tax.expand(skills)
            overlap = sum(w for s, w in weights.items() if s in expanded) / total_w
            scores.append(round(0.6 * overlap + 0.4 * float(sim), 4))
        return scores

    # ---------------------------------------------------------------- résumé
    def _rule_summary(self, profile: dict, offer: dict, matched: list[str], lang: str) -> str:
        d = profile.get("derived", {})
        headline = profile.get("headline")
        edu = next((e for e in profile.get("education", []) if e.get("degree")), None)
        years = d.get("total_experience_years") or 0
        parts = []
        if lang == "en":
            if headline:
                parts.append(f"{headline}.")
            if edu:
                inst = f" ({edu['institution']})" if edu.get("institution") else ""
                prefix = "Currently enrolled in" if edu.get("current") else "Education:"
                parts.append(f"{prefix} {edu['degree']}{inst}.")
            if years >= 1:
                parts.append(f"{years:g} years of experience including internships "
                             f"and work-study programmes.")
            if matched:
                parts.append(f"Key skills for the {offer.get('title')} position: {', '.join(matched[:7])}.")
        else:
            if headline:
                parts.append(f"{headline}.")
            if edu:
                verb = "En cours de formation :" if edu.get("current") else "Formation :"
                parts.append(f"{verb} {edu['degree']}"
                             f"{' (' + edu['institution'] + ')' if edu.get('institution') else ''}.")
            if years >= 1:
                y = f"{years:.1f}".replace(".", ",").replace(",0", "")
                parts.append(f"{y} ans d'expérience, stages et alternance compris.")
            if matched:
                parts.append(f"Compétences clés en lien avec le poste de {offer.get('title')} : "
                             f"{', '.join(matched[:7])}.")
        return " ".join(p for p in parts if p).replace("..", ".")

    def _llm_rewrite(self, profile: dict, offer: dict, summary: str, experiences: list[dict],
                     lang: str) -> tuple[str, list[dict], str | None]:
        """Reformulation générative contrôlée. Retourne (résumé, expériences, motif de rejet)."""
        facts = {
            "summary": summary,
            "experiences": [{"title": e["title"], "organization": e["organization"], "bullets": e["bullets"]}
                            for e in experiences],
            "candidate_skills": flat_skills(profile),
        }
        system = ("Tu es un expert en rédaction de CV. Tu reformules sans JAMAIS ajouter de compétence, "
                  "technologie, diplôme, certification, chiffre ou expérience absents des faits fournis. "
                  "Tu réponds uniquement en JSON valide.")
        prompt = (
            f"Langue de sortie : {'anglais' if lang == 'en' else 'français'}.\n"
            f"Offre ciblée : {offer.get('title')} chez {offer.get('company')}.\n"
            f"Compétences demandées : {', '.join((offer.get('analysis') or {}).get('required_skills', []))}.\n"
            "Améliore la formulation du résumé (3 phrases maximum, sans « je ») et des puces d'expérience "
            "(verbes d'action, concision), en mettant en avant ce qui correspond à l'offre. Garde le même "
            "nombre d'expériences et de puces, dans le même ordre.\n"
            'Format : {"summary": "...", "experiences": [{"bullets": ["...", "..."]}]}\n'
            f"Faits :\n{json.dumps(facts, ensure_ascii=False)}"
        )
        try:
            raw = self.llm.generate(system, prompt, max_tokens=1800)
            payload = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
            new_summary = payload["summary"].strip()
            new_exps = [dict(e) for e in experiences]
            for e, upd in zip(new_exps, payload.get("experiences", [])):
                bullets = [b for b in upd.get("bullets", []) if isinstance(b, str) and b.strip()]
                if len(bullets) == len(e["bullets"]):
                    e["bullets"] = [polish_sentence(b) for b in bullets]
        except (SmartJobError, ValueError, KeyError, TypeError) as exc:
            return summary, experiences, f"réponse LLM inexploitable ({exc})"
        generated = new_summary + " " + " ".join(b for e in new_exps for b in e["bullets"])
        guard = check_grounding(generated, profile, offer)
        if not guard["ok"]:
            return summary, experiences, f"contenu non vérifiable dans le CV : {guard}"
        return new_summary, new_exps, None

    # ------------------------------------------------------------------- API
    def adapt(self, profile: dict, offer: dict, match: dict | None = None, language: str | None = None) -> dict:
        # Sans LLM, le contenu reste dans la langue du CV (aucune traduction automatique des faits).
        cv_lang = profile.get("derived", {}).get("language", "fr")
        offer_lang = (offer.get("analysis") or {}).get("language") or cv_lang
        generative = self.llm is not None and self.llm.is_generative
        lang = language or (offer_lang if generative else cv_lang)
        offer_text = f"{offer.get('title', '')}\n{offer.get('description', '')}"
        weights = _offer_skill_weights(offer)
        cand_skills = flat_skills(profile)
        cand_expanded = self.tax.expand(cand_skills)
        required = (offer.get("analysis") or {}).get("required_skills", [])
        nice = (offer.get("analysis") or {}).get("nice_to_have_skills", [])
        matched = [s for s in required + nice if s in cand_expanded]
        # ne mettre en avant que des compétences réellement présentes dans le CV
        highlighted = [s for s in matched if s in cand_skills or normalize(s) in normalize(json.dumps(profile, ensure_ascii=False))]
        changes: list[str] = []

        # Expériences
        exps = profile.get("experiences", [])
        exp_texts = [" ".join([e.get("title") or "", e.get("description") or ""]) for e in exps]
        exp_scores = self._relevance(exp_texts, offer_text, [e.get("skills", []) for e in exps], weights)
        dated = sorted(zip(exps, exp_scores), key=lambda item: item[0].get("start") or "", reverse=True)
        adapted_exps = []
        for e, relevance in dated:
            bullets = e.get("bullets") or ([e["description"]] if e.get("description") else [])
            b_scores = self._relevance(bullets, offer_text, [self.tax.extract_list(b) for b in bullets], weights)
            ordered = [b for b, _ in sorted(zip(bullets, b_scores), key=lambda t: -t[1])]
            if ordered != bullets:
                changes.append(f"Puces réordonnées pour « {e.get('title')} » (les plus pertinentes d'abord)")
            adapted_exps.append({
                "title": e.get("title"), "organization": e.get("organization"), "location": e.get("location"),
                "start": e.get("start"), "end": e.get("end"), "current": e.get("current"),
                "period_raw": e.get("period_raw"), "type": e.get("type"),
                "bullets": [polish_sentence(b) for b in ordered],
                "relevance": relevance,
            })

        # Projets
        projects = profile.get("projects", [])
        p_scores = self._relevance([f"{p['name']} {p.get('description', '')}" for p in projects], offer_text,
                                   [p.get("technologies", []) for p in projects], weights)
        proj_ranked = [p for p, _ in sorted(zip(projects, p_scores), key=lambda item: -item[1])]
        adapted_projects = [{"name": p["name"], "description": polish_sentence(p.get("description", "")),
                             "technologies": p.get("technologies", [])} for p in proj_ranked]
        if proj_ranked != projects:
            changes.append("Projets réordonnés selon leur pertinence pour l'offre")

        # Compétences : demandées d'abord, puis par catégorie
        order = {s: i for i, s in enumerate(highlighted)}
        skills_sorted = sorted(cand_skills, key=lambda s: (s not in order, order.get(s, 0), -weights.get(s, 0)))
        skills_sorted = skills_sorted[:MAX_SKILLS]
        groups: dict[str, list[str]] = {}
        if highlighted:
            groups["Compétences clés pour ce poste" if lang == "fr" else "Key skills for this role"] = [
                s for s in skills_sorted if s in order]
        for s in skills_sorted:
            if s in order:
                continue
            groups.setdefault(self.tax.category_of(s), []).append(s)
        other = profile.get("skills", {}).get("declared_other", [])
        if other:
            groups.setdefault("Autres" if lang == "fr" else "Other", []).extend(other[:8])
        soft = profile.get("skills", {}).get("soft", [])
        if soft:
            groups["Savoir-être" if lang == "fr" else "Soft skills"] = soft
        skills_groups = [{"category": k, "items": v} for k, v in groups.items() if v]
        if highlighted:
            changes.append(f"Compétences demandées mises en avant : {', '.join(highlighted[:8])}")
        if len(cand_skills) > MAX_SKILLS:
            changes.append(f"Liste de compétences limitée aux {MAX_SKILLS} plus pertinentes")

        # Résumé
        original_summary = profile.get("summary")
        summary = self._rule_summary(profile, offer, highlighted, lang)
        generator = "rules"
        if self.llm is not None and self.llm.is_generative:
            new_summary, new_exps, reason = self._llm_rewrite(profile, offer, summary, adapted_exps, lang)
            if reason:
                changes.append(f"Reformulation LLM rejetée ({reason[:160]}) : version à base de règles conservée")
            else:
                summary, adapted_exps = new_summary, new_exps
                generator = f"llm:{self.llm.name}:{self.llm.model}"
                changes.append("Résumé et puces reformulés par le LLM puis vérifiés par le garde-fou")
        changes.insert(0, "Résumé professionnel réécrit et ciblé sur l'offre" if original_summary
                       else "Résumé professionnel ajouté à partir des faits du CV")

        # Ordre des sections
        is_junior_offer = (offer.get("contract_type") in ("Stage", "Stage PFE", "Alternance") or
                           (offer.get("analysis") or {}).get("seniority") in ("Stage/Alternance", "Junior"))
        student = profile.get("derived", {}).get("seniority") == "Étudiant / jeune diplômé" or any(
            ed.get("current") for ed in profile.get("education", []))
        if is_junior_offer and student:
            order_sections = ["summary", "education", "experiences", "projects", "skills", "languages",
                              "certifications", "interests"]
            changes.append("Formation placée avant les expériences (offre junior / stage)")
        else:
            order_sections = ["summary", "experiences", "skills", "projects", "education", "languages",
                              "certifications", "interests"]
        best_proj = max(p_scores, default=0)
        best_exp = max(exp_scores, default=0)
        if best_proj > best_exp + 0.1 and adapted_projects:
            order_sections.remove("projects")
            order_sections.insert(1, "projects")
            changes.append("Projets placés en tête : plus proches de l'offre que les expériences")

        adapted = {
            "language": lang,
            "candidate": {k: v for k, v in (profile.get("personal") or {}).items()},
            "target": {"job_id": offer.get("id"), "title": offer.get("title"), "company": offer.get("company")},
            "headline": profile.get("headline"),
            "summary": summary,
            "section_order": order_sections,
            "skills": skills_groups,
            "highlighted_skills": highlighted,
            "experiences": adapted_exps,
            "projects": adapted_projects,
            "education": profile.get("education", []),
            "languages": profile.get("languages", []),
            "certifications": profile.get("certifications", []),
            "interests": profile.get("interests", []) if not is_junior_offer else profile.get("interests", [])[:4],
            "match_score": (match or {}).get("score"),
            "changes": changes,
            "generator": generator,
        }
        full_text = adapted["summary"] + " " + " ".join(b for e in adapted_exps for b in e["bullets"]) + " " + \
            " ".join(s for g in skills_groups for s in g["items"])
        adapted["grounding"] = check_grounding(full_text, profile, offer)
        return adapted
