"""Tableau de bord : indicateurs, répartition des candidatures, meilleurs matchs, activité."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from ..components import STATUS, api, chips, current_candidate_id, handle_errors, hero, score_badge


def render() -> None:
    hero("Tableau de bord", "Vue d'ensemble de votre recherche d'emploi et de l'activité des agents")
    cid = current_candidate_id()
    with handle_errors():
        d = api().get("/api/dashboard", candidate_id=cid)
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Offres collectées", d["jobs"])
        c2.metric("Offres analysées (matching)", d["matches"])
        c3.metric("Score moyen", f"{d['avg_match_score']:.0f}/100" if d["avg_match_score"] is not None else "—")
        c4.metric("Candidatures", d["applications"])
        c5.metric("Taux d'entretien", f"{d['interview_rate']:.0f} %" if d["interview_rate"] is not None else "—")

        left, right = st.columns([1.1, 1])
        with left:
            st.subheader("Candidatures par statut")
            colors = {label: color for label, color in STATUS.values()}
            df = pd.DataFrame([{"Statut": k, "Nombre": v} for k, v in d["applications_by_status"].items()])
            if df["Nombre"].sum() == 0:
                st.caption("Aucune candidature pour le moment.")
            else:
                fig = px.bar(df, x="Statut", y="Nombre", color="Statut", color_discrete_map=colors, text="Nombre")
                fig.update_layout(showlegend=False, height=300, margin=dict(l=10, r=10, t=10, b=10))
                st.plotly_chart(fig, width="stretch")
        with right:
            st.subheader("Distribution des scores")
            if d["score_distribution"]:
                fig = px.histogram(pd.DataFrame({"Score": d["score_distribution"]}), x="Score", nbins=10,
                                   range_x=[0, 100], color_discrete_sequence=["#2E75B6"])
                fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), bargap=0.08)
                st.plotly_chart(fig, width="stretch")
            else:
                st.caption("Lancez un matching pour voir la distribution des scores.")

        st.subheader("Meilleures offres pour votre profil")
        if not d["top_matches"]:
            st.caption("Aucun résultat de matching. Rendez-vous sur **Recherche d'offres**.")
        for m in d["top_matches"]:
            job = m.get("job") or {}
            st.markdown(
                f"<div class='sj-card'>{score_badge(m['score'])} &nbsp;<b>{job.get('title')}</b> "
                f"<span class='sj-muted'>— {job.get('company') or ''} · {job.get('location') or ''} · "
                f"{job.get('contract_type') or ''}</span><br>{chips(m['matched_skills'][:8], 'ok')}"
                f"{chips(m['missing_skills'][:5], 'miss')}</div>", unsafe_allow_html=True)

        a, b = st.columns(2)
        with a:
            st.subheader("Activité (14 jours)")
            if d["activity"]:
                fig = px.area(pd.DataFrame(d["activity"]), x="day", y="count", color_discrete_sequence=["#1F4E79"])
                fig.update_layout(height=240, margin=dict(l=10, r=10, t=10, b=10), xaxis_title="", yaxis_title="")
                st.plotly_chart(fig, width="stretch")
        with b:
            st.subheader("Offres par source")
            if d["jobs_by_source"]:
                fig = px.pie(names=list(d["jobs_by_source"]), values=list(d["jobs_by_source"].values()), hole=0.5)
                fig.update_layout(height=240, margin=dict(l=10, r=10, t=10, b=10))
                st.plotly_chart(fig, width="stretch")

        st.subheader("Derniers workflows multi-agents")
        wfs = api().get("/api/workflows", limit=8)
        if wfs:
            st.dataframe(pd.DataFrame([{
                "Début": w["started_at"][:19].replace("T", " "), "Type": w["kind"], "Statut": w["status"],
                "Étape": w["current_step"], "Erreur": (w["error"] or "")[:80]} for w in wfs]),
                hide_index=True, width="stretch")
        else:
            st.caption("Aucun workflow exécuté.")
