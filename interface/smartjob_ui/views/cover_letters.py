"""Lettres de motivation : génération (CoverLetterAgent), édition, validation, export PDF/DOCX."""
from __future__ import annotations

import streamlit as st

from ..components import api, handle_errors, hero, require_candidate, run_workflow
from .documents_common import download_buttons, grounding_box, pick_job


def render() -> None:
    hero("Lettres de motivation", "Lettres personnalisées par offre, rédigées à partir de votre CV et de l'offre, "
                                  "modifiables avant validation")
    cid = require_candidate()
    if not cid:
        return
    client = api()
    with handle_errors():
        job_id = pick_job(cid, "letter_job")
        llm = client.get("/api/settings")["llm"]
    if not job_id:
        return
    with st.container(border=True):
        c1, c2, c3 = st.columns(3)
        tone = c1.selectbox("Ton", ["professionnel", "chaleureux", "dynamique", "sobre"])
        language = c2.selectbox("Langue", ["auto", "fr", "en"], help="auto : langue du CV (ou de l'offre avec un LLM)")
        c3.markdown(f"Générateur : **{llm['effective_provider']}**")
        motivation = st.text_area("Motivation personnelle (facultatif, intégrée telle quelle)",
                                  placeholder="Ex. : je suis attiré·e par votre engagement pour…", height=80)
        if st.button("Générer la lettre", type="primary"):
            run_workflow("cover_letter", "Rédaction de la lettre", candidate_id=cid, job_ids=[job_id], tone=tone,
                         language=None if language == "auto" else language, motivation=motivation or None)
    with handle_errors():
        docs = client.get("/api/documents", candidate_id=cid, job_id=job_id, kind="cover_letter")
    if not docs:
        st.caption("Aucune lettre pour cette offre.")
        return
    versions = {d["id"]: d for d in docs}
    doc_id = st.selectbox("Version", list(versions), format_func=lambda i: (
        f"v{versions[i]['version']} · {versions[i]['status']} · {versions[i]['generator']} · "
        f"{versions[i]['created_at'][:16]}"))
    with handle_errors():
        doc = client.get(f"/api/documents/{doc_id}")
    letter = doc["content"]
    left, right = st.columns([1.6, 1])
    with left:
        text = st.text_area("Texte de la lettre (modifiable)", doc["text"], height=520, key=f"letter-{doc_id}")
        if st.button("Enregistrer mes modifications", disabled=text == doc["text"]):
            with handle_errors():
                client.put(f"/api/documents/{doc_id}", {"text": text})
                st.success("Nouvelle version enregistrée (PDF et DOCX régénérés).")
                st.rerun()
    with right:
        st.markdown(f"**Générée par** : {letter.get('generator')}")
        for note in letter.get("notes", []):
            st.warning(note)
        grounding_box(letter)
        if letter.get("missing_skills"):
            st.caption("Compétences de l'offre absentes du CV (jamais présentées comme acquises) : "
                       + ", ".join(letter["missing_skills"]))
        download_buttons(doc, "Lettre_motivation")
        if doc["status"] != "validated":
            if st.button("Valider la lettre", type="primary"):
                with handle_errors():
                    client.post(f"/api/documents/{doc_id}/validate")
                    st.rerun()
        else:
            st.success("Lettre validée ✔")
