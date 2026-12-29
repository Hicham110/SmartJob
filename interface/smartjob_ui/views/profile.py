"""Configuration du profil (corrections manuelles) et des critères de recherche."""
from __future__ import annotations

import streamlit as st

from smartjob_ai.skills import get_taxonomy

from ..components import CONTRACTS, api, handle_errors, hero, require_candidate


def _split(text: str) -> list[str]:
    return [x.strip() for x in text.replace(";", ",").split(",") if x.strip()]


def render() -> None:
    hero("Profil & critères", "Corrigez les informations extraites et définissez vos critères de recherche")
    cid = require_candidate()
    if not cid:
        return
    client = api()
    with handle_errors():
        cand = client.get(f"/api/candidates/{cid}")
        crit = client.get(f"/api/candidates/{cid}/criteria")
        meta_sources = [s["name"] for s in client.get("/api/sources")]
    profile = cand["profile"]
    personal = profile.get("personal", {})
    tab_profile, tab_criteria = st.tabs(["🧑 Profil", "🎯 Critères de recherche"])

    with tab_profile:
        st.caption("Ces corrections sont prises en compte par tous les agents (matching, CV adapté, lettres). "
                   "N'ajoutez que des compétences que vous possédez réellement.")
        with st.form("profile_form"):
            c1, c2 = st.columns(2)
            full_name = c1.text_input("Nom complet", personal.get("full_name") or "")
            email = c2.text_input("E-mail", personal.get("email") or "")
            phone = c1.text_input("Téléphone", personal.get("phone") or "")
            location = c2.text_input("Localisation", personal.get("location") or "")
            linkedin = c1.text_input("LinkedIn", personal.get("linkedin") or "")
            github = c2.text_input("GitHub", personal.get("github") or "")
            headline = st.text_input("Titre professionnel", profile.get("headline") or "")
            summary = st.text_area("Résumé", profile.get("summary") or "", height=110)
            current_skills = [s["name"] for s in profile.get("skills", {}).get("technical", [])]
            tax = get_taxonomy()
            options = sorted(set(current_skills) | {n for n, e in tax.entries.items() if e.kind == "technical"})
            skills = st.multiselect("Compétences techniques", options, default=current_skills)
            soft_options = sorted({n for n, e in tax.entries.items() if e.kind == "soft"} |
                                  set(profile.get("skills", {}).get("soft", [])))
            soft = st.multiselect("Savoir-être", soft_options, default=profile.get("skills", {}).get("soft", []))
            other = st.text_input("Autres compétences (hors référentiel, séparées par des virgules)",
                                  ", ".join(profile.get("skills", {}).get("declared_other", [])))
            if st.form_submit_button("Enregistrer le profil", type="primary"):
                existing = {s["name"]: s for s in profile.get("skills", {}).get("technical", [])}
                profile["personal"] = {**personal, "full_name": full_name or None, "email": email or None,
                                       "phone": phone or None, "location": location or None,
                                       "linkedin": linkedin or None, "github": github or None}
                profile["headline"] = headline or None
                profile["summary"] = summary or None
                profile.setdefault("skills", {})
                profile["skills"]["technical"] = [existing.get(s) or {"name": s, "category": tax.category_of(s),
                                                                      "mentions": 0, "declared": True,
                                                                      "added_by_user": True} for s in skills]
                profile["skills"]["soft"] = soft
                profile["skills"]["declared_other"] = _split(other)
                with handle_errors():
                    client.put(f"/api/candidates/{cid}", {"profile": profile})
                    st.success("Profil enregistré.")

    with tab_criteria:
        with st.form("criteria_form"):
            c1, c2 = st.columns(2)
            keywords = c1.text_input("Mots-clés (postes, intitulés)", ", ".join(crit["keywords"]),
                                     help="Ex. : data scientist, ingénieur IA")
            technologies = c2.text_input("Technologies", ", ".join(crit["technologies"]), help="Ex. : Python, NLP")
            domain = c1.text_input("Domaine", crit.get("domain") or "", help="Ex. : santé, finance, e-commerce")
            companies = c2.text_input("Entreprises ciblées", ", ".join(crit["companies"]))
            countries = c1.text_input("Pays", ", ".join(crit["countries"]), help="Ex. : France, Belgique")
            cities = c2.text_input("Villes", ", ".join(crit["cities"]))
            contracts = st.multiselect("Types de contrat", CONTRACTS, default=[c for c in crit["contract_types"]
                                                                               if c in CONTRACTS])
            c3, c4 = st.columns(2)
            max_age = c3.number_input("Publiées depuis moins de (jours, 0 = indifférent)", 0, 365,
                                      crit.get("max_age_days") or 0)
            remote = c4.toggle("Télétravail uniquement", crit.get("remote_only", False))
            sources = st.multiselect("Sources d'offres (vide = sources par défaut des paramètres)", meta_sources,
                                     default=[s for s in crit.get("sources", []) if s in meta_sources])
            if st.form_submit_button("Enregistrer les critères", type="primary"):
                with handle_errors():
                    client.put(f"/api/candidates/{cid}/criteria", {
                        "keywords": _split(keywords), "technologies": _split(technologies), "domain": domain or None,
                        "companies": _split(companies), "countries": _split(countries), "cities": _split(cities),
                        "contract_types": contracts, "max_age_days": int(max_age) or None, "remote_only": remote,
                        "sources": sources})
                    st.success("Critères enregistrés : ils seront utilisés par le JobSearchAgent.")
