"""Consultation détaillée d'une offre : description, exigences analysées, score, documents, actions."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from ..components import (
    api,
    chips,
    current_candidate_id,
    handle_errors,
    hero,
    offer_title,
    run_workflow,
    score_badge,
    status_pill,
)
from ..navigation import goto

COMPONENT_LABELS = {"skills": "Compétences", "text": "Texte", "experience": "Expérience",
                    "education": "Formation", "languages": "Langues", "preferences": "Préférences"}


def render() -> None:
    hero("Détail d'une offre", "Exigences extraites, compatibilité avec votre profil et documents associés")
    client = api()
    cid = current_candidate_id()
    with handle_errors():
        jobs = client.get("/api/jobs", limit=500)
    if not jobs:
        st.info("Aucune offre enregistrée.")
        return
    ids = [j["id"] for j in jobs]
    current = st.session_state.get("job_id", ids[0])
    job_id = st.selectbox("Offre", ids, index=ids.index(current) if current in ids else 0,
                          format_func=lambda i: offer_title(next(j for j in jobs if j["id"] == i)))
    st.session_state["job_id"] = job_id
    with handle_errors():
        job = client.get(f"/api/jobs/{job_id}", candidate_id=cid)
    a = job.get("analysis") or {}
    m = job.get("match")
    st.markdown(f"## {job['title']}")
    st.markdown(f"**{job.get('company') or 'Entreprise non précisée'}** · {job.get('location') or '—'} · "
                f"{job.get('contract_type') or 'contrat non précisé'}{' · télétravail' if job.get('remote') else ''}"
                f" · source : `{job['source']}`" + (f" · publiée le {job['published_at'][:10]}"
                                                     if job.get("published_at") else ""))
    if job.get("salary"):
        st.caption(f"Rémunération : {job['salary']}")
    if job.get("url"):
        st.link_button("Voir l'offre d'origine", job["url"])

    left, right = st.columns([1.5, 1])
    with left:
        st.subheader("Description")
        st.markdown(job.get("description", "").replace("\n", "  \n"))
    with right:
        st.subheader("Analyse de l'offre")
        st.markdown("**Compétences requises**<br>" + (chips(a.get("required_skills", [])) or "—"),
                    unsafe_allow_html=True)
        st.markdown("**Appréciées**<br>" + (chips(a.get("nice_to_have_skills", []), "opt") or "—"),
                    unsafe_allow_html=True)
        st.markdown("**Savoir-être**<br>" + (chips(a.get("soft_skills", []), "ok") or "—"), unsafe_allow_html=True)
        st.write(f"Expérience demandée : {a.get('required_years') or 'non précisée'} an(s) · "
                 f"Niveau : {'Bac+' + str(a['required_education_level']) if a.get('required_education_level') is not None else 'non précisé'}"
                 f" · Langues : {', '.join(a.get('required_languages', [])) or '—'} · Séniorité : "
                 f"{a.get('seniority') or '—'}")
        if cid and m:
            st.subheader("Compatibilité")
            st.markdown(score_badge(m["score"]) + f" &nbsp;**{m['label']}**", unsafe_allow_html=True)
            comp = m["breakdown"].get("components", {})
            fig = go.Figure(go.Scatterpolar(r=[comp.get(k, 0) for k in COMPONENT_LABELS] + [comp.get("skills", 0)],
                                            theta=list(COMPONENT_LABELS.values()) + ["Compétences"], fill="toself",
                                            line_color="#2E75B6"))
            fig.update_layout(polar=dict(radialaxis=dict(range=[0, 100])), height=300, showlegend=False,
                              margin=dict(l=30, r=30, t=20, b=20))
            st.plotly_chart(fig, width="stretch")
            st.text(m["explanation"])
        elif cid:
            st.info("Pas encore de score pour ce profil.")
            if st.button("Calculer le score"):
                run_workflow("match", "Matching", candidate_id=cid)
                st.rerun()

    if not cid:
        return
    st.divider()
    st.subheader("Candidature")
    app = job.get("application")
    c1, c2, c3, c4 = st.columns(4)
    if app:
        c1.markdown("Statut : " + status_pill(app["status"]), unsafe_allow_html=True)
    elif c1.button("Sauvegarder l'offre"):
        with handle_errors():
            client.post("/api/applications", {"candidate_id": cid, "job_id": job_id})
            st.rerun()
    fav = job.get("is_favorite")
    if c2.button("Retirer des favoris" if fav else "Ajouter aux favoris"):
        with handle_errors():
            client.patch(f"/api/jobs/{job_id}/favorite", {"is_favorite": not fav})
            st.rerun()
    if c3.button("Générer CV adapté + lettre", type="primary"):
        run_workflow("documents", "Génération des documents", candidate_id=cid, job_ids=[job_id], min_score=0.0)
        st.rerun()
    if app and c4.button("Ouvrir le suivi"):
        goto("candidatures")
    docs = job.get("documents") or []
    if docs:
        st.markdown("**Documents générés**")
        for d in docs:
            kind = "CV adapté" if d["kind"] == "cv" else "Lettre"
            st.markdown(f"- {kind} v{d['version']} · {d['status']} · {d['generator']} · {d['created_at'][:16]}")
