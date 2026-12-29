"""Interface Streamlit de SmartJob.

Lancement : ``scripts/start_ui.sh`` (ou ``streamlit run interface/app.py``).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for sub in ("config", "database", "python-ai", "backend", "interface"):
    p = str(ROOT / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import streamlit as st  # noqa: E402

from smartjob_ui.api import APIError  # noqa: E402
from smartjob_ui.components import api, inject_css  # noqa: E402
from smartjob_ui.navigation import PAGES  # noqa: E402
from smartjob_ui.views import (  # noqa: E402
    applications,
    cover_letters,
    cv_adaptation,
    cv_upload,
    dashboard,
    job_detail,
    jobs,
    matching,
    profile,
    settings,
)

st.set_page_config(page_title="SmartJob", page_icon="💼", layout="wide", initial_sidebar_state="expanded")
inject_css()


def select_profile() -> bool:
    client = api()
    if not client.health():
        st.error("SmartJob ne peut pas joindre le serveur. Lancez `SmartJob-Windows.cmd start` "
                 "sous Windows, ou `bash scripts/start_all.sh` sous Linux et macOS.")
        return False
    try:
        candidates = client.get("/api/candidates")
    except APIError as exc:
        st.error(exc.message)
        return False

    if not candidates:
        st.session_state.pop("candidate_id", None)
        return True

    labels = {c["id"]: c.get("full_name") or f"Profil {c['id']}" for c in candidates}
    current = st.session_state.get("candidate_id")
    if current not in labels:
        current = next(iter(labels))
    st.session_state["candidate_id"] = current

    with st.sidebar:
        if len(labels) == 1:
            st.caption(f"CV actif · {labels[current]}")
        else:
            if st.session_state.get("active_candidate") != current:
                st.session_state["active_candidate"] = current

            def change_profile() -> None:
                st.session_state["candidate_id"] = st.session_state["active_candidate"]

            st.selectbox("CV actif", list(labels), format_func=labels.__getitem__, key="active_candidate",
                         on_change=change_profile)
    return True


PAGES.update({
    "cv": st.Page(cv_upload.render, title="Importer un CV", default=True),
    "candidatures": st.Page(applications.render, title="Mes candidatures", url_path="candidatures"),
    "profil": st.Page(profile.render, title="Profil et critères", url_path="profil"),
    "offres": st.Page(jobs.render, title="Recherche d’offres", url_path="offres"),
    "matching": st.Page(matching.render, title="Résultats de recherche", url_path="matching"),
    "offre": st.Page(job_detail.render, title="Détail d’une offre", url_path="offre"),
    "cv-adaptes": st.Page(cv_adaptation.render, title="CV adaptés", url_path="cv-adaptes"),
    "lettres": st.Page(cover_letters.render, title="Lettres de motivation", url_path="lettres"),
    "dashboard": st.Page(dashboard.render, title="Tableau de bord", url_path="dashboard"),
    "parametres": st.Page(settings.render, title="Paramètres et agents", url_path="parametres"),
})
page = st.navigation(list(PAGES.values()), position="hidden")

with st.sidebar:
    st.header("SmartJob")
    st.page_link(PAGES["cv"])
    st.page_link(PAGES["candidatures"])
    with st.expander("Outils avancés"):
        for name in ("profil", "offres", "matching", "offre", "cv-adaptes", "lettres", "dashboard", "parametres"):
            st.page_link(PAGES[name])

if select_profile():
    page.run()
