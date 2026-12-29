"""Recherche d'offres : lancement des workflows (recherche, workflow complet, import d'URL) et catalogue."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ..components import CONTRACTS, api, current_candidate_id, handle_errors, hero, run_workflow
from ..navigation import goto


def render() -> None:
    hero("Recherche d'offres", "Le JobSearchAgent interroge les sources, filtre, analyse les exigences et "
                               "élimine les doublons")
    client = api()
    cid = current_candidate_id()
    with handle_errors():
        sources = client.get("/api/sources")
    with st.expander("Sources disponibles", expanded=False):
        st.dataframe(pd.DataFrame([{
            "Source": s["name"], "Description": s["description"], "Activée par défaut": "✅" if s["enabled"] else "—",
            "Configurée": "✅" if s["configured"] else ("🔑 clé requise" if s["requires_credentials"] else "—")}
            for s in sources]), hide_index=True, width="stretch")
        st.caption("Les APIs publiques nécessitent un accès Internet. « demo » contient des offres fictives "
                   "destinées aux tests hors-ligne.")

    a, b = st.columns(2)
    with a, st.container(border=True):
        st.markdown("#### 🔎 Rechercher et classer")
        st.caption("Recherche selon vos critères (page Profil & critères) puis matching automatique.")
        chosen = st.multiselect("Sources pour cette recherche (vide = critères/paramètres)",
                                [s["name"] for s in sources], key="search_sources")
        if st.button("Lancer la recherche", type="primary", disabled=cid is None):
            with handle_errors():
                criteria = client.get(f"/api/candidates/{cid}/criteria")
                if chosen:
                    criteria["sources"] = chosen
                wf = run_workflow("search", "Recherche + matching", candidate_id=cid, criteria=criteria)
                if wf and wf["status"] == "succeeded":
                    st.success(f"{(wf['result'].get('search_jobs') or {}).get('offers', 0)} offre(s) retenue(s). "
                               "Consultez **Résultats du matching**.")
    with b, st.container(border=True):
        st.markdown("#### 🚀 Workflow complet")
        st.caption("Recherche → matching → CV adaptés et lettres pour les meilleures offres → candidatures préparées.")
        top_n = st.slider("Nombre d'offres à préparer", 1, 10, 3)
        min_score = st.slider("Score minimal", 0, 100, 55)
        if st.button("Lancer le workflow complet", disabled=cid is None):
            with handle_errors():
                criteria = client.get(f"/api/candidates/{cid}/criteria")
                if chosen:
                    criteria["sources"] = chosen
                wf = run_workflow("full", "Workflow complet", candidate_id=cid, criteria=criteria, top_n=top_n,
                                  min_score=float(min_score))
                if wf and wf["status"] == "succeeded":
                    st.success("Dossiers préparés : voir **Mes candidatures**.")

    with st.container(border=True):
        st.markdown("#### 🔗 Importer une offre depuis son URL")
        st.caption("Lecture des données structurées schema.org/JobPosting, dans le respect du robots.txt du site.")
        url = st.text_input("URL de l'offre", placeholder="https://…")
        if st.button("Importer", disabled=not url):
            run_workflow("import_offer", "Import d'offre", url=url, candidate_id=cid)

    st.subheader("Offres enregistrées")
    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    q = f1.text_input("Recherche plein texte", key="jobs_q")
    city = f2.text_input("Ville", key="jobs_city")
    contract = f3.selectbox("Contrat", ["Tous"] + CONTRACTS, key="jobs_contract")
    fav = f4.toggle("Favoris uniquement", key="jobs_fav")
    with handle_errors():
        rows = client.get("/api/jobs", q=q or None, city=city or None,
                          contract_type=None if contract == "Tous" else contract, favorite=True if fav else None)
        if not rows:
            st.caption("Aucune offre. Lancez une recherche.")
            return
        df = pd.DataFrame([{
            "id": r["id"], "★": "★" if r["is_favorite"] else "", "Intitulé": r["title"], "Entreprise": r["company"],
            "Lieu": r["location"], "Contrat": r["contract_type"], "Télétravail": "oui" if r["remote"] else "",
            "Source": r["source"], "Publiée": (r["published_at"] or "")[:10],
            "Compétences": ", ".join(r["skills"][:6])} for r in rows])
        event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                             column_config={"id": None})
        selected = event.selection.rows if event and event.selection else []
        if selected:
            job_id = int(df.iloc[selected[0]]["id"])
            if st.button(f"Ouvrir le détail de l'offre #{job_id}", type="primary"):
                goto("offre", job_id=job_id)
