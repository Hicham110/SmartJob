"""Remise de lots approuvés et suivi durable des tentatives externes."""
from __future__ import annotations

import base64
import json
import re
import smtplib
import ssl
from email import policy
from email.parser import BytesParser
from email.utils import make_msgid
from pathlib import Path

import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from smartjob_config import get_settings
from smartjob_db.models import SubmissionAttempt

from .applications import change_status, get_application
from .storage import get_candidate, get_document
from .submissions import _contact_email, application_channel, prepare_handoff


def _smtp(draft: str) -> None:
    settings = get_settings()
    message = BytesParser(policy=policy.SMTP).parsebytes(base64.b64decode(draft))
    del message["X-Unsent"]
    message["From"] = settings.smtp_from
    message["Message-ID"] = make_msgid()
    tls = ssl.create_default_context()
    if settings.smtp_starttls:
        connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
    else:
        connection = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20, context=tls)
    try:
        if settings.smtp_starttls:
            connection.starttls(context=tls)
        if settings.smtp_user:
            connection.login(settings.smtp_user, settings.smtp_password)
        connection.send_message(message)
    finally:
        # Une rupture de connexion après le retour de send_message ne change pas l'accusé SMTP.
        connection.close()


def _greenhouse_request(db, app):
    """Retourne les paramètres d'un formulaire simple autorisé, ou None."""
    if app.job.source != "greenhouse":
        return None
    raw = (app.job.raw or {}).get("source_raw", {})
    board, job_id = raw.get("greenhouse_board"), raw.get("greenhouse_job_id")
    if not isinstance(board, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", board) or type(job_id) is not int:
        return None
    keys = json.loads(get_settings().greenhouse_submit_keys or "{}")
    key = keys.get(board) if isinstance(keys, dict) else None
    if not isinstance(key, str) or not key:
        return None
    url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"
    info = requests.get(url, params={"questions": "true"}, timeout=12, allow_redirects=False)
    info.raise_for_status()
    if info.status_code != 200:
        return None
    schema = info.json()
    if not isinstance(schema.get("questions"), list):
        return None
    if any(schema.get(group) for group in
           ("location_questions", "compliance", "demographic_questions", "data_compliance")):
        return None
    profile = get_candidate(db, app.candidate_id).profile.get("personal", {})
    names = (profile.get("full_name") or "").strip().split(maxsplit=1)
    email = _contact_email(profile.get("email"))
    if len(names) != 2 or not email:
        return None
    fields = {"first_name": names[0], "last_name": names[1], "email": email}
    if profile.get("phone"):
        fields["phone"] = profile["phone"]
    supported = set(fields) | {"resume", "cover_letter"}
    for question in schema["questions"]:
        if question.get("required") and not any(
            field.get("name") in supported for field in question.get("fields", [])
        ):
            return None
    files = {}
    for field, identifier, name in (("resume", app.cv_document_id, "CV.pdf"),
                                     ("cover_letter", app.letter_document_id, "Lettre.pdf")):
        pdf = get_document(db, identifier).files.get("pdf")
        if not pdf:
            return None
        file = Path(pdf)
        files[field] = (name, file.read_bytes(), "application/pdf")
    return url, key, fields, files


def _send_greenhouse(request):
    url, key, fields, files = request
    response = requests.post(url, auth=(key, ""), data=fields, files=files,
                             timeout=20, allow_redirects=False)
    response.raise_for_status()
    if response.status_code != 200:
        raise RuntimeError("Réponse de dépôt inattendue")


def _record(db, application_id, state, message):
    attempt = db.get(SubmissionAttempt, application_id)
    attempt.state = state
    attempt.message = message
    db.commit()
    return {"state": state, "message": message}


def deliver_one(db: Session, application_id: int, approval: dict) -> dict:
    app = get_application(db, application_id)
    attempt = db.get(SubmissionAttempt, application_id)
    if attempt:
        state = "unknown" if attempt.state == "sending" else attempt.state
        return {"state": state, "message": attempt.message}
    if app.submitted_at:
        return {"state": "sent", "message": "Dépôt déjà confirmé."}
    plan = application_channel(app)
    payload = prepare_handoff(db, app, approval, simulation=True)
    settings = get_settings()
    method = plan["method"]
    greenhouse = None
    if method == "website":
        try:
            greenhouse = _greenhouse_request(db, app)
        except (requests.RequestException, ValueError, OSError):
            greenhouse = None
    if method != "demo" and not (
        (method == "email" and settings.smtp_host and _contact_email(settings.smtp_from)) or greenhouse
    ):
        db.commit()
        return {**payload, "state": "manual", "message": "Complétez le dépôt avec ce lien ou brouillon."}

    db.add(SubmissionAttempt(application_id=application_id, state="sending",
                             message="Envoi réservé. Vérifiez le canal avant toute nouvelle tentative."))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"state": "unknown", "message": "Ce dossier est déjà pris en charge."}
    if method == "demo":
        return _record(db, application_id, "simulated", "Dépôt simulé. Aucun e-mail envoyé.")

    try:
        if greenhouse:
            _send_greenhouse(greenhouse)
        else:
            _smtp(payload["draft"])
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused):
        return _record(db, application_id, "failed", "Envoi refusé par le serveur de messagerie.")
    except requests.HTTPError as exc:
        if exc.response is not None and 400 <= exc.response.status_code < 500:
            return _record(db, application_id, "failed", "Dépôt refusé par la plateforme.")
        return _record(db, application_id, "unknown", "Réponse du dépôt indéterminée. Vérifiez la plateforme.")
    except (OSError, smtplib.SMTPException, requests.RequestException, RuntimeError):
        return _record(db, application_id, "unknown", "Envoi non confirmé. Vérifiez le canal avant de réessayer.")

    # L'approbation correspond au plan vérifié et inscrit avant la réservation.
    change_status(db, application_id, "sent", confirm_submission=True, channel=method,
                  note="Dépôt accepté par le canal configuré.")
    return _record(db, application_id, "sent", "Accepté par le canal de candidature.")
