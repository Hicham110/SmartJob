"""Import et analyse du CV (exécutée par le CVAnalysisAgent), consultation du profil extrait."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ..navigation import PAGES, goto
from ..components import api, chips, current_candidate_id, handle_errors, run_workflow


def _show_profile(c: dict) -> None:
    p = c["profile"] or {}
    personal = p.get("personal", {})
    derived = p.get("derived", {})
    extraction = derived.get("extraction", {})
    st.markdown(f"### {personal.get('full_name') or 'Nom non détecté'}")
    if p.get("headline"):
        st.markdown(f"**{p['headline']}**")
    cols = st.columns(4)
    cols[0].metric("Complétude", f"{derived.get('completeness', 0)} %")
    cols[1].metric("Expérience", f"{derived.get('total_experience_years', 0)} an(s)")
    cols[2].metric("Niveau d'études", (derived.get("education_label") or "—").split(" (")[0],
                   help=derived.get("education_label"))
    cols[3].metric("Séniorité", derived.get("seniority") or "—")
    st.caption(f"Fichier : {c.get('source_filename') or '—'} · extraction : {c.get('extraction_method') or '—'}"
               f"{' · OCR sur ' + str(extraction.get('ocr_pages')) + ' page(s)' if extraction.get('ocr_pages') else ''}"
               f" · langue : {derived.get('language', '?')}")
    contact = " · ".join(x for x in (personal.get("email"), personal.get("phone"), personal.get("location"),
                                     personal.get("linkedin"), personal.get("github")) if x)
    st.write(contact or "Coordonnées non détectées")
    if p.get("summary"):
        st.info(p["summary"])

    tabs = st.tabs(["Compétences", "Expériences", "Formation", "Projets", "Langues & autres", "JSON"])
    with tabs[0]:
        tech = p.get("skills", {}).get("technical", [])
        by_cat: dict[str, list[str]] = {}
        for s in tech:
            by_cat.setdefault(s.get("category", "Autre"), []).append(s["name"])
        for cat, names in sorted(by_cat.items()):
            st.markdown(f"**{cat}**<br>{chips(names)}", unsafe_allow_html=True)
        if p.get("skills", {}).get("declared_other"):
            st.markdown(f"**Autres (hors référentiel)**<br>{chips(p['skills']['declared_other'], 'opt')}",
                        unsafe_allow_html=True)
        st.markdown(f"**Savoir-être**<br>{chips(p.get('skills', {}).get('soft', []), 'ok')}", unsafe_allow_html=True)
    with tabs[1]:
        for e in p.get("experiences", []):
            kind = {"internship": "Stage", "work-study": "Alternance", "job": "Emploi"}.get(e.get("type"), "")
            st.markdown(f"<div class='sj-card'><h4>{e.get('title') or '?'} — {e.get('organization') or ''}</h4>"
                        f"<span class='sj-muted'>{e.get('period_raw') or ''} · {e.get('location') or ''} · {kind} · "
                        f"{e.get('duration_months', 0)} mois</span></div>", unsafe_allow_html=True)
            for b in e.get("bullets", []):
                st.markdown(f"- {b}")
        if not p.get("experiences"):
            st.caption("Aucune expérience détectée.")
    with tabs[2]:
        for ed in p.get("education", []):
            st.markdown(f"<div class='sj-card'><h4>{ed.get('degree') or '?'}</h4><span class='sj-muted'>"
                        f"{ed.get('institution') or ''} · {(ed.get('start') or '')[:4]}–{(ed.get('end') or '')[:4]}"
                        f"{' · en cours' if ed.get('current') else ''} · {ed.get('level_label') or ''}</span></div>",
                        unsafe_allow_html=True)
    with tabs[3]:
        for pr in p.get("projects", []):
            st.markdown(f"**{pr['name']}** — {pr.get('description', '')}<br>{chips(pr.get('technologies', []))}",
                        unsafe_allow_html=True)
    with tabs[4]:
        if p.get("languages"):
            st.dataframe(pd.DataFrame(p["languages"]).rename(columns={"language": "Langue", "level": "Niveau"}),
                         hide_index=True)
        st.write("**Certifications** : " + (", ".join(p.get("certifications", [])) or "—"))
        st.write("**Centres d'intérêt** : " + (", ".join(p.get("interests", [])) or "—"))
    with tabs[5]:
        st.json(p, expanded=False)


def render() -> None:
    st.title("Préparez vos candidatures à partir de votre CV")
    st.write("SmartJob lit votre CV, cherche les offres compatibles et prépare un CV adapté "
             "et une lettre de motivation pour chaque offre retenue.")
    st.caption("Vous choisissez les dossiers à envoyer, après avoir relu les documents.")

    client = api()
    active_id = current_candidate_id()
    with st.container(border=True):
        f = st.file_uploader("Choisir un CV", type=["pdf", "docx", "txt"],
                             help="Formats acceptés : PDF, Word et TXT.")
        update_current = False
        if active_id:
            with st.expander("Options du CV"):
                update_current = st.checkbox("Remplacer le CV du profil actif")
        if st.button("Rechercher et préparer mes dossiers", type="primary", disabled=f is None):
            with handle_errors():
                up = client.upload_cv(f.name, f.getvalue())
                wf = run_workflow("full", "Préparation des dossiers", compact=True,
                                  upload_path=up["upload_path"], candidate_id=active_id if update_current else None)
                if wf and wf["status"] == "succeeded":
                    summary = wf["result"].get("summary") or {}
                    if summary.get("candidate_id"):
                        st.session_state["candidate_id"] = summary["candidate_id"]
                    if summary.get("application_ids"):
                        goto("candidatures", prepared_application=summary["application_ids"][0])
                    st.info("Aucun dossier préparé pour cette recherche. Les offres retenues doivent "
                            "atteindre le seuil de correspondance.")
                    st.page_link(PAGES["matching"], label="Voir les résultats de recherche")

    if active_id:
        with st.expander("Profil extrait du CV"):
            with handle_errors():
                _show_profile(client.get(f"/api/candidates/{active_id}"))
                if st.checkbox("Confirmer la suppression de ce profil et de ses dossiers"):
                    if st.button("Supprimer définitivement le profil"):
                        client.delete(f"/api/candidates/{active_id}")
                        st.session_state.pop("candidate_id", None)
                        st.rerun()
