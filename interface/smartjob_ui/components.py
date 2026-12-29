"""Composants et utilitaires partagés par les pages Streamlit."""
from __future__ import annotations

import html
from contextlib import contextmanager

import streamlit as st

from .api import APIError, SmartJobAPI

STATUS = {
    "to_review": ("À examiner", "#6B7280"),
    "to_apply": ("À postuler", "#2563EB"),
    "sent": ("Envoyée", "#7C3AED"),
    "interview": ("Entretien", "#D97706"),
    "rejected": ("Refusée", "#DC2626"),
    "accepted": ("Acceptée", "#059669"),
}
STEP_LABELS = {
    "PLAN": "Plan du workflow", "ANALYZE_CV": "Analyse du CV", "SEARCH_JOBS": "Recherche des offres",
    "IMPORT_OFFER": "Import de l'offre", "MATCH": "Matching & classement", "ADAPT_CV": "Adaptation du CV",
    "COVER_LETTER": "Lettres de motivation", "PREPARE_APPLICATIONS": "Préparation des candidatures",
}
CONTRACTS = ["CDI", "CDD", "Stage", "Alternance", "Freelance", "Intérim", "Temps partiel"]

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1250px;}
.sj-card {border: 1px solid rgba(49,51,63,0.12); border-radius: 12px; padding: 14px 18px; margin-bottom: 10px;
          background: var(--secondary-background-color);}
.sj-card h4 {margin: 0 0 4px 0; font-size: 1.02rem;}
.sj-muted {color: #6B7280; font-size: 0.86rem;}
.sj-chip {display: inline-block; padding: 2px 10px; margin: 2px 4px 2px 0; border-radius: 999px; font-size: 0.8rem;
          background: #E8F0FA; color: #1F4E79; border: 1px solid #C9DAEE;}
.sj-chip.ok {background: #E7F6EE; color: #0F6B3E; border-color: #BFE6CF;}
.sj-chip.miss {background: #FDECEC; color: #9B1C1C; border-color: #F6C7C7;}
.sj-chip.opt {background: #FFF6E5; color: #8A5300; border-color: #F5DDAE;}
.sj-score {display: inline-block; min-width: 54px; text-align: center; font-weight: 700; border-radius: 10px;
           padding: 4px 8px; color: white;}
.sj-pill {display: inline-block; padding: 2px 10px; border-radius: 999px; color: white; font-size: 0.78rem;
          font-weight: 600;}
.sj-hero {padding: 18px 22px; border-radius: 14px; color: white; margin-bottom: 18px;
          background: linear-gradient(120deg, #1F4E79 0%, #2E75B6 60%, #3FA0D8 100%);}
.sj-hero h1 {color: white; margin: 0; font-size: 1.7rem;}
.sj-hero p {margin: 4px 0 0 0; opacity: 0.92;}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def api() -> SmartJobAPI:
    if "api" not in st.session_state:
        st.session_state["api"] = SmartJobAPI()
    return st.session_state["api"]


def hero(title: str, subtitle: str) -> None:
    st.markdown(f"<div class='sj-hero'><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>",
                unsafe_allow_html=True)


@contextmanager
def handle_errors():
    try:
        yield
    except APIError as exc:
        st.error(f"**{exc.message}**")
        if exc.details:
            with st.expander("Détails techniques"):
                st.json(exc.details)


def score_color(score: float | None) -> str:
    if score is None:
        return "#9CA3AF"
    if score >= 75:
        return "#059669"
    if score >= 60:
        return "#2563EB"
    if score >= 45:
        return "#D97706"
    return "#DC2626"


def score_badge(score: float | None) -> str:
    text = "—" if score is None else f"{score:.0f}"
    return f"<span class='sj-score' style='background:{score_color(score)}'>{text}</span>"


def status_pill(status: str) -> str:
    label, color = STATUS.get(status, (status, "#6B7280"))
    return f"<span class='sj-pill' style='background:{color}'>{label}</span>"


def chips(items, kind: str = "") -> str:
    return "".join(f"<span class='sj-chip {kind}'>{html.escape(str(i))}</span>" for i in items or [])


def current_candidate_id() -> int | None:
    return st.session_state.get("candidate_id")


def require_candidate() -> int | None:
    cid = current_candidate_id()
    if cid is None:
        st.info("Importez d’abord un CV ou sélectionnez un CV actif dans le menu.")
    return cid


def run_workflow(kind: str, label: str, *, compact: bool = False, **payload) -> dict | None:
    """Lance un workflow (exécuté par les agents JADE) et affiche sa progression en direct."""
    client = api()
    try:
        wf = client.start_workflow(kind, **payload)
    except APIError as exc:
        st.error(f"**Impossible de lancer le workflow** : {exc.message}")
        return None
    description = f"{label}…" if compact else f"{label} — coordonné par le ManagerAgent…"
    with st.status(description, expanded=not compact) as box:
        shown: set = set()

        def on_update(w: dict) -> None:
            for ev in w.get("steps", []):
                key = (ev.get("step"), ev.get("status"))
                if key in shown:
                    continue
                shown.add(key)
                name = STEP_LABELS.get(ev.get("step"), ev.get("step"))
                if compact:
                    if ev["status"] == "started":
                        box.update(label=name)
                    continue
                agent = ev.get("agent", "")
                if ev["status"] == "started":
                    st.write(f"⏳ **{name}** — confié à `{agent}`")
                elif ev["status"] == "completed":
                    secs = (ev.get("duration_ms") or 0) / 1000
                    st.write(f"✅ **{name}** terminé par `{agent}` ({secs:.1f} s)")
                elif ev["status"] == "skipped":
                    reason = (ev.get("summary") or {}).get("reason") or ""
                    st.write(f"⏭️ **{name}** ignoré : {reason}")
                elif ev["status"] == "failed":
                    st.write(f"❌ **{name}** en échec : {ev.get('error')}")

        try:
            wf = client.wait_workflow(wf["id"], on_update)
        except APIError as exc:
            box.update(label=exc.message, state="error")
            return None
        if wf["status"] == "succeeded":
            box.update(label=f"{label} — terminé", state="complete", expanded=False)
            for w in (wf.get("result", {}).get("summary") or {}).get("warnings", []):
                st.warning(w)
        else:
            box.update(label=f"{label} — échec", state="error", expanded=True)
            st.error(wf.get("error") or "Échec du workflow")
    return wf


def offer_title(job: dict) -> str:
    company = f" — {job['company']}" if job.get("company") else ""
    return f"{job.get('title', '?')}{company}"
