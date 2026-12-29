"""Suivi des candidatures : statuts, validation explicite avant envoi, notes, historique."""
from __future__ import annotations

import base64

import pandas as pd
import streamlit as st

from ..components import STATUS, api, current_candidate_id, handle_errors
from ..navigation import PAGES

TRANSITIONS = {
    "to_review": ["to_apply", "rejected"],
    "to_apply": ["to_review", "rejected"],
    "sent": ["interview", "rejected", "accepted"],
    "interview": ["interview", "accepted", "rejected"],
    "rejected": ["to_review"],
    "accepted": [],
}


@st.dialog("Relire et postuler")
def confirm_send(app: dict) -> None:
    client = api()
    job = app["job"] or {}
    st.write(f"**{job.get('title')}** — {job.get('company') or ''}")
    channel = app["submission"]
    method = channel["method"]
    if method == "demo":
        st.info("Offre fictive de démonstration. Vous pouvez consulter les documents générés.")
    elif method == "manual":
        st.info("L’annonce ne fournit aucun canal de candidature vérifiable.")

    document_ids = (app["cv_document_id"], app["letter_document_id"])
    if not all(document_ids):
        st.warning("Le dossier doit contenir un CV adapté et une lettre.")
        return

    with handle_errors():
        for label, document_id in zip(("CV adapté", "Lettre de motivation"), document_ids):
            document = client.get(f"/api/documents/{document_id}")
            with st.expander(label):
                st.text(document.get("text") or "")
                st.download_button(f"Télécharger {label}", client.download(document_id, "pdf"),
                                   file_name=f"{label}.pdf", mime="application/pdf",
                                   key=f"review-{document_id}", on_click="ignore")
        if method not in {"email", "website"}:
            return
        destination = channel["destination"]
        st.caption("Adresse e-mail" if method == "email" else "Lien de candidature")
        st.text(destination)
        approved = st.checkbox("J’ai vérifié les deux documents et la destination.")
        approval = {
            "approved": approved, "cv_document_id": document_ids[0], "letter_document_id": document_ids[1],
            "method": method, "destination": destination,
        }
        key = f"handoff-{app['id']}"
        fingerprint = (method, destination, *document_ids)
        action = "Préparer le brouillon e-mail" if method == "email" else "Valider et afficher le lien"
        if st.button(action, type="primary", disabled=not approved):
            result = client.post(f"/api/applications/{app['id']}/handoff", approval)
            st.session_state[key] = (fingerprint, result)

        handoff = st.session_state.get(key)
        if not approved or not handoff or handoff[0] != fingerprint:
            return
        result = handoff[1]
        if method == "email":
            st.download_button("Télécharger le brouillon e-mail", base64.b64decode(result["draft"]),
                               file_name="candidature.eml", mime="message/rfc822", on_click="ignore")
            st.caption("Ouvrez le brouillon dans votre messagerie et envoyez-le.")
        else:
            st.link_button("Ouvrir l’annonce ou le formulaire de candidature", result["destination"])
        if st.button("Je confirme avoir déposé la candidature"):
            client.patch(f"/api/applications/{app['id']}/status", {
                "status": "sent", "confirm_submission": True, "channel": method})
            st.session_state.pop(key, None)
            st.rerun()


def _tracking(client, app: dict) -> None:
    app_id = app["id"]
    options = TRANSITIONS.get(app["status"], [])
    if options:
        target = st.selectbox("Nouveau statut", options, format_func=lambda status: STATUS[status][0],
                              key=f"status-{app_id}")
        note = st.text_input("Commentaire", key=f"note-{app_id}")
        if st.button("Mettre à jour le statut"):
            with handle_errors():
                client.patch(f"/api/applications/{app_id}/status", {"status": target, "note": note})
                st.rerun()

    notes = st.text_area("Notes personnelles", app.get("notes") or "", key=f"notes-{app_id}")
    if st.button("Enregistrer les notes"):
        with handle_errors():
            client.patch(f"/api/applications/{app_id}/notes", {"notes": notes})
            st.toast("Notes enregistrées")

    if st.checkbox("Afficher l’historique de ce dossier", key=f"history-{app_id}"):
        with handle_errors():
            detail = client.get(f"/api/applications/{app_id}")
            for event in reversed(detail["events"]):
                date = event["created_at"][:16].replace("T", " ")
                state = STATUS[event["to_status"]][0]
                note = f" · {event['note']}" if event["note"] else ""
                st.write(f"{date} · {state}{note}")


def _operation_history(client) -> None:
    with handle_errors():
        logs = client.get("/api/history", limit=150)
        if logs:
            st.dataframe(pd.DataFrame([{
                "Date": log["created_at"][:19].replace("T", " "),
                "Acteur": log["actor"], "Opération": log["action"],
                "Objet": f"{log['entity'] or ''} {log['entity_id'] or ''}",
                "Détails": str(log["details"])[:120],
            } for log in logs]), hide_index=True, width="stretch", height=320)


def _dossier_name(app: dict) -> str:
    job = app["job"] or {}
    name = job.get("title") or f"Candidature {app['id']}"
    if job.get("company"):
        name += f" — {job['company']}"
    return f"{name} · {STATUS[app['status']][0]}"


def render() -> None:
    st.title("Mes candidatures")
    cid = current_candidate_id()
    if not cid:
        st.info("Importez un CV pour que SmartJob prépare vos premiers dossiers.")
        st.page_link(PAGES["cv"], label="Importer un CV")
        return

    client = api()
    apps = None
    with handle_errors():
        apps = client.get("/api/applications", candidate_id=cid)
    if apps is None:
        return
    if not apps:
        st.info("Aucun dossier préparé pour ce CV.")
        st.page_link(PAGES["cv"], label="Retour à l’import du CV")
        return

    priority = {"to_apply": 0, "to_review": 1}
    by_id = {app["id"]: app for app in sorted(apps, key=lambda app: priority.get(app["status"], 2))}
    prepared = st.session_state.pop("prepared_application", None)
    key = "selected_application"
    if prepared in by_id:
        st.session_state[key] = prepared
    elif st.session_state.get(key) not in by_id:
        st.session_state[key] = next(iter(by_id))
    app_id = st.selectbox("Choisir un dossier", list(by_id), key=key,
                          format_func=lambda identifier: _dossier_name(by_id[identifier]))
    app = by_id[app_id]
    job = app["job"] or {}
    with st.container(border=True):
        st.subheader(job.get("title") or "Dossier de candidature")
        metadata = [job.get("company"), STATUS[app["status"]][0]]
        if app["match_score"] is not None:
            metadata.append(f"Correspondance {app['match_score']:.0f}/100")
        st.caption(" · ".join(item for item in metadata if item))
        if app["status"] == "to_apply":
            st.write("Relisez le CV adapté, la lettre et la destination avant de postuler.")
            if st.button("Relire et postuler", type="primary"):
                with handle_errors():
                    confirm_send(client.get(f"/api/applications/{app_id}"))
        elif app["status"] == "to_review":
            st.info("Ce dossier doit être examiné. Vérifiez les pièces dans les outils avancés.")
        elif app.get("submitted_at"):
            st.write(f"Envoi confirmé le {app['submitted_at'][:10]}.")

    with st.expander("Notes, statut et historique"):
        _tracking(client, app)
        if st.checkbox("Afficher le journal des opérations"):
            _operation_history(client)
