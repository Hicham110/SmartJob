"""CV adaptés : génération (CVAdaptationAgent), consultation des modifications, édition, export."""
from __future__ import annotations

import streamlit as st

from ..components import api, chips, handle_errors, hero, require_candidate, run_workflow
from .documents_common import download_buttons, grounding_box, pick_job

SECTION_NAMES = {"summary": "Profil", "experiences": "Expériences", "skills": "Compétences", "projects": "Projets",
                 "education": "Formation", "languages": "Langues", "certifications": "Certifications",
                 "interests": "Centres d'intérêt"}


def render() -> None:
    hero("CV adaptés", "Un CV ciblé par offre : expériences pertinentes, compétences demandées en avant, "
                       "sans jamais rien inventer")
    cid = require_candidate()
    if not cid:
        return
    client = api()
    with handle_errors():
        job_id = pick_job(cid, "cv_job")
    if not job_id:
        return
    if st.button("Générer un CV adapté pour cette offre", type="primary"):
        run_workflow("adapt_cv", "Adaptation du CV", candidate_id=cid, job_ids=[job_id])
    with handle_errors():
        docs = client.get("/api/documents", candidate_id=cid, job_id=job_id, kind="cv")
    if not docs:
        st.caption("Aucun CV adapté pour cette offre.")
        return
    versions = {d["id"]: d for d in docs}
    doc_id = st.selectbox("Version", list(versions), format_func=lambda i: (
        f"v{versions[i]['version']} · {versions[i]['status']} · {versions[i]['generator']} · "
        f"{versions[i]['created_at'][:16]}"))
    with handle_errors():
        doc = client.get(f"/api/documents/{doc_id}")
    cv = doc["content"]
    left, right = st.columns([1.4, 1])
    with left:
        st.markdown(f"### {cv.get('candidate', {}).get('full_name') or ''}")
        st.caption(cv.get("headline") or "")
        st.markdown("**Ordre des sections** : " + " → ".join(SECTION_NAMES.get(s, s)
                                                           for s in cv.get("section_order", [])))
        st.info(cv.get("summary") or "")
        for g in cv.get("skills", []):
            st.markdown(f"**{g['category']}**<br>{chips(g['items'], 'ok' if 'clé' in g['category'].lower() or 'key' in g['category'].lower() else '')}",
                        unsafe_allow_html=True)
        for e in cv.get("experiences", []):
            st.markdown(f"**{e.get('title')} — {e.get('organization') or ''}** "
                        f"<span class='sj-muted'>{e.get('period_raw') or ''}</span>", unsafe_allow_html=True)
            for b in e.get("bullets", []):
                st.markdown(f"- {b}")
    with right:
        st.markdown("#### Modifications apportées")
        for change in cv.get("changes", []):
            st.markdown(f"- {change}")
        grounding_box(cv)
        st.markdown("#### Export")
        download_buttons(doc, "CV_adapte")
        if doc["status"] != "validated":
            if st.button("Valider ce CV"):
                with handle_errors():
                    client.post(f"/api/documents/{doc_id}/validate")
                    st.rerun()
        else:
            st.success("CV validé ✔")

    with st.expander("✏️ Modifier le résumé et les puces (crée une nouvelle version)"):
        with st.form(f"edit-cv-{doc_id}"):
            summary = st.text_area("Résumé", cv.get("summary") or "", height=120)
            new_exps = []
            for i, e in enumerate(cv.get("experiences", [])):
                text = st.text_area(f"Puces — {e.get('title')}", "\n".join(e.get("bullets", [])), key=f"b{doc_id}-{i}")
                new_exps.append({**e, "bullets": [l.strip() for l in text.splitlines() if l.strip()]})
            if st.form_submit_button("Enregistrer et régénérer PDF/DOCX", type="primary"):
                with handle_errors():
                    client.put(f"/api/documents/{doc_id}", {"content": {"summary": summary,
                                                                       "experiences": new_exps}})
                    st.success("Nouvelle version enregistrée.")
                    st.rerun()
