"""Résultats du matching : classement, scores, compétences manquantes, sélection pour génération."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ..components import api, chips, handle_errors, hero, require_candidate, run_workflow, score_badge
from ..navigation import goto


def render() -> None:
    hero("Résultats du matching", "Score de compatibilité sur 100 calculé par le MatchingAgent (compétences, "
                                  "TF-IDF/cosinus, sémantique, expérience, formation, langues)")
    cid = require_candidate()
    if not cid:
        return
    client = api()
    c1, c2 = st.columns([3, 1])
    min_score = c1.slider("Score minimal affiché", 0, 100, 0, step=5)
    if c2.button("Recalculer le matching", help="Compare le profil à toutes les offres enregistrées"):
        run_workflow("match", "Matching", candidate_id=cid)
    with handle_errors():
        matches = client.get("/api/matches", candidate_id=cid, min_score=min_score)
    if not matches:
        st.info("Aucun résultat : lancez une recherche d'offres ou recalculez le matching.")
        return
    df = pd.DataFrame([{
        "job_id": m["job_id"], "Rang": i + 1, "Score": m["score"], "Évaluation": m["label"],
        "Intitulé": m["job"]["title"], "Entreprise": m["job"]["company"], "Lieu": m["job"]["location"],
        "Contrat": m["job"]["contract_type"], "Compétences manquantes": ", ".join(m["missing_skills"][:5])}
        for i, m in enumerate(matches)])
    st.caption("Sélectionnez une ou plusieurs offres pour générer CV adaptés et lettres.")
    event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
                         column_config={"job_id": None, "Score": st.column_config.ProgressColumn(
                             "Score", min_value=0, max_value=100, format="%.0f")})
    selected_ids = [int(df.iloc[i]["job_id"]) for i in (event.selection.rows if event else [])]
    if selected_ids:
        a, b, c = st.columns(3)
        if a.button(f"Générer CV + lettre ({len(selected_ids)})", type="primary"):
            run_workflow("documents", "Génération des documents", candidate_id=cid, job_ids=selected_ids,
                         min_score=0.0)
        if b.button("Sauvegarder comme candidatures"):
            with handle_errors():
                for jid in selected_ids:
                    client.post("/api/applications", {"candidate_id": cid, "job_id": jid})
                st.success("Offres sauvegardées dans le suivi (statut « À examiner »).")
        if len(selected_ids) == 1 and c.button("Voir le détail"):
            goto("offre", job_id=selected_ids[0])

    st.subheader("Explications")
    for m in matches[:15]:
        job = m["job"]
        with st.expander(f"{m['score']:.0f}/100 · {job['title']} — {job.get('company') or ''}"):
            st.markdown(score_badge(m["score"]) + f" &nbsp;**{m['label']}**", unsafe_allow_html=True)
            st.text(m["explanation"])
            b = m["breakdown"]
            comp = b.get("components", {})
            st.bar_chart(pd.DataFrame({"Score": comp}).rename(index={
                "skills": "Compétences", "text": "Similarité texte", "experience": "Expérience",
                "education": "Formation", "languages": "Langues", "preferences": "Préférences"}), horizontal=True,
                height=220)
            st.markdown("Compétences couvertes : " + chips(b["skills"].get("matched", []), "ok"),
                        unsafe_allow_html=True)
            st.markdown("Requises manquantes : " + (chips(b["skills"].get("missing_required", []), "miss") or "—"),
                        unsafe_allow_html=True)
            st.markdown("« Plus » non couverts : " + (chips(b["skills"].get("missing_optional", []), "opt") or "—"),
                        unsafe_allow_html=True)
