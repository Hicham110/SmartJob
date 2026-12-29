"""Canaux publiés dans les offres et remise du dossier après validation."""
from __future__ import annotations

import base64
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from sqlalchemy.orm import Session

from smartjob_config import get_settings
from smartjob_config.exceptions import ConsentRequiredError, NotFoundError, ValidationError
from smartjob_db.models import Application, ApplicationStatus, JobOffer

from .storage import get_document, log_operation


def _contact_email(value) -> str | None:
    if isinstance(value, str) and len(value) <= 254:
        value = value.strip()
        if re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value):
            return value
    return None


def _web_url(value) -> str | None:
    if not isinstance(value, str) or len(value) > 2000:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch == "\\" for ch in value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"https", "http"} and parsed.hostname and not (parsed.username or parsed.password):
            return value
    except ValueError:
        pass
    return None


def offer_channel(job: JobOffer) -> dict:
    if job.source == "demo":
        return {"method": "demo", "destination": None}
    raw = (job.raw or {}).get("source_raw")
    if not isinstance(raw, dict):
        raw = {}
    for key in ("application_email", "apply_email"):
        address = _contact_email(raw.get(key))
        if address:
            return {"method": "email", "destination": address}
    # Accepte une adresse dans le texte uniquement si elle suit une consigne de candidature.
    for line in (job.description or "").splitlines():
        if not re.search(r"(?i)envoyez|postulez|send your (?:cv|resume)|apply (?:by|via)", line):
            continue
        address = re.search(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", line)
        if address and _contact_email(address.group()):
            return {"method": "email", "destination": address.group()}
    for value in (raw.get("apply_url"), raw.get("application_url"), job.url):
        if isinstance(value, str) and value.lower().startswith("mailto:"):
            address = _contact_email(unquote(value[7:].split("?", 1)[0]))
            if address:
                return {"method": "email", "destination": address}
        url = _web_url(value)
        if url:
            return {"method": "website", "destination": url}
    return {"method": "manual", "destination": None}


def application_channel(app: Application) -> dict:
    if app.submission_plan:
        return {"method": app.submission_plan.method, "destination": app.submission_plan.destination}
    return offer_channel(app.job)


def prepare_handoff(db: Session, app: Application, approval: dict, *, simulation: bool = False) -> dict:
    if not approval["approved"]:
        raise ConsentRequiredError("Relisez et validez le dossier avant de préparer la postulation.")
    if app.status != ApplicationStatus.TO_APPLY:
        raise ValidationError("Ce dossier doit être au statut « À postuler ».")
    channel = application_channel(app)
    cv_id, letter_id = app.cv_document_id, app.letter_document_id
    if not cv_id or not letter_id:
        raise ValidationError("Le CV adapté et la lettre doivent être disponibles.")
    expected = (cv_id, letter_id, channel["method"], channel["destination"])
    received = tuple(approval[k] for k in ("cv_document_id", "letter_document_id", "method", "destination"))
    if received != expected:
        raise ValidationError("Le dossier ou le canal a changé. Rechargez la page et relisez-le.")
    method, destination = channel["method"], channel["destination"]
    if method not in {"email", "website"} and not (simulation and method == "demo"):
        raise ValidationError("Aucun canal de candidature utilisable pour cette offre.")

    files = []
    root = get_settings().documents_dir.resolve()
    for doc_id, kind, name in ((cv_id, "cv", "CV.pdf"), (letter_id, "cover_letter", "Lettre.pdf")):
        doc = get_document(db, doc_id)
        formats = doc.files or {}
        ext = next((fmt for fmt in ("pdf", "docx", "txt") if formats.get(fmt)), "pdf")
        name = Path(name).stem + "." + ext
        path = formats.get(ext)
        if doc.candidate_id != app.candidate_id or doc.job_id != app.job_id or doc.kind != kind:
            raise ValidationError("Les documents doivent appartenir à cette candidature.")
        file = Path(path).resolve() if path else None
        if file is None or not file.is_relative_to(root) or not file.is_file():
            raise NotFoundError(f"Pièce jointe indisponible : {name}")
        files.append((name, file))

    output = dict(channel)
    if method == "email":
        address = _contact_email(destination)
        if not address:
            raise ValidationError("L’adresse de candidature est invalide.")
        message = EmailMessage(policy=SMTP)
        message["To"] = address
        message["Subject"] = "Candidature – " + " ".join(app.job.title.split())
        message["X-Unsent"] = "1"
        message.set_content("Bonjour,\n\nVous trouverez ci-joints mon CV et ma lettre de motivation.\n\nCordialement,\n")
        for name, file in files:
            mime = {"pdf": "application/pdf", "txt": "text/plain",
                    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[file.suffix.lower()[1:]]
            main, sub = mime.split("/", 1)
            message.add_attachment(file.read_bytes(), maintype=main, subtype=sub, filename=name)
        output["draft"] = base64.b64encode(message.as_bytes()).decode("ascii")
    elif method == "website" and not _web_url(destination):
        raise ValidationError("Le lien de candidature est invalide.")

    log_operation(db, "submission.handoff_approved", actor="user", entity="application", entity_id=app.id,
                  details={"method": method, "destination": destination, "cv_document_id": cv_id,
                           "letter_document_id": letter_id})
    return output
