"""Éléments communs aux pages « CV adaptés » et « Lettres de motivation »."""
from __future__ import annotations

import streamlit as st

from ..api import APIError
from ..components import api, offer_title


def pick_job(cid: int, key: str) -> int | None:
    """Sélection d'une offre : celles ayant un score, sinon toutes."""
    client = api()
    matches = client.get("/api/matches", candidate_id=cid)
    jobs = [m["job"] for m in matches] or client.get("/api/jobs", limit=300)
    if not jobs:
        st.info("Aucune offre disponible : lancez d'abord une recherche.")
        return None
    scores = {m["job_id"]: m["score"] for m in matches}
    ids = [j["id"] for j in jobs]
    current = st.session_state.get("job_id")
    return st.selectbox("Offre ciblée", ids, index=ids.index(current) if current in ids else 0, key=key,
                        format_func=lambda i: (f"{scores[i]:.0f}/100 · " if i in scores else "") +
                        offer_title(next(j for j in jobs if j["id"] == i)))


def download_buttons(doc: dict, prefix: str) -> None:
    client = api()
    cols = st.columns(len(doc.get("formats", [])) or 1)
    for col, fmt in zip(cols, doc.get("formats", [])):
        try:
            data = client.download(doc["id"], fmt)
        except APIError as exc:
            col.warning(exc.message)
            continue
        mime = "application/pdf" if fmt == "pdf" else \
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        col.download_button(f"Télécharger {fmt.upper()}", data, file_name=f"{prefix}_v{doc['version']}.{fmt}",
                            mime=mime, key=f"dl-{doc['id']}-{fmt}", width="stretch")


def grounding_box(content: dict) -> None:
    g = content.get("grounding") or {}
    if not g:
        return
    if g.get("ok"):
        st.success("Garde-fou : aucune compétence, diplôme ou certification absent de votre CV n'est mentionné.",
                   icon="🛡️")
    else:
        st.error(f"Garde-fou : éléments non présents dans le CV détectés — {g}", icon="🛡️")
