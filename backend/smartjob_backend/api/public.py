"""API utilisée par l'interface Streamlit (préfixe ``/api``)."""
from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from smartjob_config import get_settings
from smartjob_config.exceptions import NotFoundError, UnsupportedFormatError, ValidationError
from smartjob_db import get_db
from smartjob_db.models import (
    STATUS_LABELS,
    AgentMessage,
    Application,
    ApplicationStatus,
    Candidate,
    GeneratedDocument,
    JobOffer,
    MatchResult,
    OperationLog,
    SubmissionAttempt,
    WorkflowRun,
    utcnow,
)

from smartjob_ai.cv.extractor import SUPPORTED_EXTENSIONS
from smartjob_ai.jobs.providers import PROVIDERS
from smartjob_ai.letters.generator import letter_to_text, text_to_letter

from ..react_ui import require_ui_or_token
from ..serializers import (
    application_to_dict,
    candidate_to_dict,
    criteria_to_dict,
    document_to_dict,
    event_to_dict,
    job_to_dict,
    log_to_dict,
    match_to_dict,
    message_to_dict,
    workflow_to_dict,
)
from ..services import ai, app_settings, applications, jade_client, storage, submissions, workflows

router = APIRouter(prefix="/api", dependencies=[Depends(require_ui_or_token)])


# ---------------------------------------------------------------- modèles
class CandidateUpdate(BaseModel):
    profile: dict


class CriteriaUpdate(BaseModel):
    keywords: list[str] | str | None = None
    technologies: list[str] | str | None = None
    domain: str | None = None
    countries: list[str] | str | None = None
    cities: list[str] | str | None = None
    companies: list[str] | str | None = None
    contract_types: list[str] | None = None
    remote_only: bool | None = None
    max_age_days: int | None = None
    sources: list[str] | None = None


class WorkflowCreate(BaseModel):
    kind: str
    candidate_id: int | None = None
    upload_path: str | None = None
    criteria: dict | None = None
    job_ids: list[int] | None = None
    top_n: int | None = Field(default=None, ge=0, le=20)
    min_score: float | None = Field(default=None, ge=0, le=100)
    url: str | None = None
    tone: str | None = None
    language: str | None = None
    motivation: str | None = None


class StatusChange(BaseModel):
    status: str
    note: str = ""
    confirm_submission: bool = False
    channel: str | None = None


class SubmissionApproval(BaseModel):
    approved: bool = False
    cv_document_id: int
    letter_document_id: int
    method: str
    destination: str | None = None


class DeliveryItem(SubmissionApproval):
    application_id: int


class DeliveryRequest(BaseModel):
    approved: bool = False
    items: list[DeliveryItem] = Field(min_length=1, max_length=20)


class ApplicationCreate(BaseModel):
    candidate_id: int
    job_id: int
    status: str = "to_review"
    note: str = ""


class NotesUpdate(BaseModel):
    notes: str


class DocumentUpdate(BaseModel):
    text: str | None = None
    content: dict | None = None


class FavoriteUpdate(BaseModel):
    is_favorite: bool


# ------------------------------------------------------------ tableau de bord
@router.get("/dashboard", tags=["ui"])
def dashboard(candidate_id: int | None = None, db: Session = Depends(get_db)):
    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    app_filter = [Application.candidate_id == candidate_id] if candidate_id else []
    by_status = {s.value: 0 for s in ApplicationStatus}
    for status, n in db.execute(select(Application.status, func.count()).where(*app_filter)
                                .group_by(Application.status)).all():
        by_status[status.value] = n
    match_filter = [MatchResult.candidate_id == candidate_id] if candidate_id else []
    avg_score = db.scalar(select(func.avg(MatchResult.score)).where(*match_filter))
    scores = [s for (s,) in db.execute(select(MatchResult.score).where(*match_filter)).all()]
    sources = dict(db.execute(select(JobOffer.source, func.count()).group_by(JobOffer.source)).all())
    since = utcnow() - timedelta(days=14)
    timeline = [{"day": str(d), "count": n} for d, n in db.execute(
        select(func.date(OperationLog.created_at), func.count()).where(OperationLog.created_at >= since)
        .group_by(func.date(OperationLog.created_at)).order_by(func.date(OperationLog.created_at))).all()]
    top = db.scalars(select(MatchResult).where(*match_filter).order_by(MatchResult.score.desc()).limit(5)).all()
    sent = sum(by_status[s] for s in ("sent", "interview", "rejected", "accepted"))
    return {
        "candidates": count(Candidate),
        "jobs": count(JobOffer),
        "favorites": count(JobOffer, JobOffer.is_favorite.is_(True)),
        "matches": count(MatchResult, *match_filter),
        "documents": count(GeneratedDocument, *([GeneratedDocument.candidate_id == candidate_id]
                                                if candidate_id else [])),
        "workflows": count(WorkflowRun),
        "workflows_failed": count(WorkflowRun, WorkflowRun.status == "failed"),
        "applications": sum(by_status.values()),
        "applications_by_status": {STATUS_LABELS[ApplicationStatus(k)]: v for k, v in by_status.items()},
        "interview_rate": round(100 * (by_status["interview"] + by_status["accepted"]) / sent, 1) if sent else None,
        "avg_match_score": round(float(avg_score), 1) if avg_score is not None else None,
        "score_distribution": scores,
        "jobs_by_source": sources,
        "activity": timeline,
        "top_matches": [match_to_dict(m) for m in top],
    }


@router.get("/status", tags=["ui"])
def platform_status(db: Session = Depends(get_db)):
    return {"ai": ai.status(app_settings.llm_overrides(db)), "jade": jade_client.platform_status()}


# ------------------------------------------------------------------ CV
@router.post("/cv/upload", tags=["cv"])
async def upload_cv(file: UploadFile = File(...)):
    settings = get_settings()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(f"Format {ext or 'inconnu'} non supporté (PDF, DOCX ou TXT)")
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ValidationError(f"Fichier trop volumineux (max {settings.max_upload_mb} Mo)")
    if not data:
        raise ValidationError("Fichier vide")
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in Path(file.filename).name)
    dest = Path(settings.uploads_dir) / f"{uuid.uuid4().hex[:12]}_{safe_name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return {"upload_path": str(dest), "filename": file.filename, "size": len(data)}


@router.get("/candidates", tags=["cv"])
def list_candidates(db: Session = Depends(get_db)):
    rows = db.scalars(select(Candidate).order_by(Candidate.updated_at.desc())).all()
    return [candidate_to_dict(c, with_profile=False) for c in rows]


@router.get("/candidates/{candidate_id}", tags=["cv"])
def get_candidate(candidate_id: int, db: Session = Depends(get_db)):
    return candidate_to_dict(storage.get_candidate(db, candidate_id))


@router.put("/candidates/{candidate_id}", tags=["cv"])
def update_candidate(candidate_id: int, body: CandidateUpdate, db: Session = Depends(get_db)):
    c = storage.save_candidate(db, body.profile, candidate_id=candidate_id, actor="user")
    return candidate_to_dict(c)


@router.delete("/candidates/{candidate_id}", tags=["cv"])
def delete_candidate(candidate_id: int, db: Session = Depends(get_db)):
    c = storage.get_candidate(db, candidate_id)
    db.delete(c)
    storage.log_operation(db, "candidate.deleted", actor="user", entity="candidate", entity_id=candidate_id)
    return {"deleted": candidate_id}


@router.get("/candidates/{candidate_id}/criteria", tags=["cv"])
def get_criteria(candidate_id: int, db: Session = Depends(get_db)):
    return criteria_to_dict(storage.get_or_create_criteria(db, candidate_id))


@router.put("/candidates/{candidate_id}/criteria", tags=["cv"])
def put_criteria(candidate_id: int, body: CriteriaUpdate, db: Session = Depends(get_db)):
    return criteria_to_dict(storage.update_criteria(db, candidate_id, body.model_dump(exclude_unset=True)))


# ------------------------------------------------------------- workflows
@router.get("/workflows/kinds", tags=["workflows"])
def workflow_kinds():
    return workflows.WORKFLOW_KINDS


@router.post("/workflows", tags=["workflows"], status_code=202)
def create_workflow(body: WorkflowCreate, db: Session = Depends(get_db)):
    payload = body.model_dump(exclude={"kind"}, exclude_none=True)
    run = workflows.start_workflow(db, body.kind, payload)
    return workflow_to_dict(run)


@router.get("/workflows", tags=["workflows"])
def list_workflows(limit: int = 30, candidate_id: int | None = None, db: Session = Depends(get_db)):
    return [workflow_to_dict(w) for w in workflows.list_workflows(db, limit, candidate_id)]


@router.get("/workflows/latest-search", tags=["workflows"])
def latest_candidate_search(candidate_id: int = Query(ge=1), db: Session = Depends(get_db)):
    workflow = db.scalar(select(WorkflowRun).where(
        WorkflowRun.candidate_id == candidate_id,
        WorkflowRun.kind == "full",
        WorkflowRun.status == "succeeded",
    ).order_by(WorkflowRun.started_at.desc()).limit(1))
    return workflow_to_dict(workflow) if workflow else None


@router.get("/workflows/{workflow_id}", tags=["workflows"])
def get_workflow(workflow_id: str, db: Session = Depends(get_db)):
    w = storage.get_workflow(db, workflow_id)
    msgs = db.scalars(select(AgentMessage).where(AgentMessage.workflow_id == workflow_id)
                      .order_by(AgentMessage.sent_at, AgentMessage.id)).all()
    return {**workflow_to_dict(w), "messages": [message_to_dict(m) for m in msgs]}


@router.get("/workflows/{workflow_id}/matches", tags=["workflows"])
def get_workflow_matches(workflow_id: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                         db: Session = Depends(get_db)):
    workflow = storage.get_workflow(db, workflow_id)
    query = select(MatchResult).where(MatchResult.workflow_id == workflow.id)
    rows = db.scalars(query.order_by(MatchResult.rank.asc(), MatchResult.id.asc())
                     .offset(offset).limit(limit + 1)).all()
    selected = set((workflow.result.get("summary") or {}).get("selected_job_ids") or
                   (workflow.result.get("match") or {}).get("selected_for_documents") or [])
    return {
        "offers": [{**match_to_dict(row), "selected": row.job_id in selected} for row in rows[:limit]],
        "more": len(rows) > limit,
    }


@router.get("/agents", tags=["workflows"])
def agents():
    return jade_client.platform_status()


# ------------------------------------------------------------------ offres
@router.get("/sources", tags=["jobs"])
def sources():
    from smartjob_ai.jobs.search_service import JobSearchService

    return JobSearchService().available_sources()


@router.get("/jobs", tags=["jobs"])
def list_jobs(q: str | None = None, source: str | None = None, city: str | None = None,
              contract_type: str | None = None, favorite: bool | None = None, limit: int = Query(200, le=1000),
              db: Session = Depends(get_db)):
    query = select(JobOffer)
    if q:
        like = f"%{q}%"
        query = query.where(or_(JobOffer.title.ilike(like), JobOffer.company.ilike(like),
                                JobOffer.description.ilike(like)))
    if source:
        query = query.where(JobOffer.source == source)
    if city:
        query = query.where(or_(JobOffer.city.ilike(f"%{city}%"), JobOffer.location.ilike(f"%{city}%")))
    if contract_type:
        query = query.where(JobOffer.contract_type == contract_type)
    if favorite is not None:
        query = query.where(JobOffer.is_favorite.is_(favorite))
    rows = db.scalars(query.order_by(JobOffer.published_at.desc().nullslast(), JobOffer.id.desc())
                      .limit(limit)).all()
    return [job_to_dict(j, full=False) for j in rows]


@router.get("/jobs/{job_id}", tags=["jobs"])
def get_job(job_id: int, candidate_id: int | None = None, db: Session = Depends(get_db)):
    j = storage.get_offer(db, job_id)
    data = job_to_dict(j)
    if candidate_id:
        m = storage.get_match(db, candidate_id, job_id)
        data["match"] = match_to_dict(m, with_job=False) if m else None
        app = db.scalar(select(Application).where(Application.candidate_id == candidate_id,
                                                  Application.job_id == job_id))
        data["application"] = application_to_dict(app) if app else None
        docs = db.scalars(select(GeneratedDocument).where(GeneratedDocument.candidate_id == candidate_id,
                                                          GeneratedDocument.job_id == job_id)
                          .order_by(GeneratedDocument.created_at.desc())).all()
        data["documents"] = [document_to_dict(d, with_content=False) for d in docs]
    return data


@router.patch("/jobs/{job_id}/favorite", tags=["jobs"])
def set_favorite(job_id: int, body: FavoriteUpdate, db: Session = Depends(get_db)):
    j = storage.get_offer(db, job_id)
    j.is_favorite = body.is_favorite
    storage.log_operation(db, "job.favorite" if body.is_favorite else "job.unfavorite", actor="user",
                          entity="job_offer", entity_id=job_id)
    return job_to_dict(j, full=False)


# ---------------------------------------------------------------- matching
@router.get("/matches", tags=["matching"])
def list_matches(candidate_id: int, min_score: float = 0, limit: int = 200, db: Session = Depends(get_db)):
    return [match_to_dict(m) for m in storage.list_matches(db, candidate_id, min_score, limit)]


# --------------------------------------------------------------- documents
@router.get("/documents", tags=["documents"])
def list_documents(candidate_id: int | None = None, job_id: int | None = None, kind: str | None = None,
                   db: Session = Depends(get_db)):
    q = select(GeneratedDocument)
    if candidate_id:
        q = q.where(GeneratedDocument.candidate_id == candidate_id)
    if job_id:
        q = q.where(GeneratedDocument.job_id == job_id)
    if kind:
        q = q.where(GeneratedDocument.kind == kind)
    return [document_to_dict(d, with_content=False)
            for d in db.scalars(q.order_by(GeneratedDocument.created_at.desc())).all()]


@router.get("/documents/{document_id}", tags=["documents"])
def get_document(document_id: int, db: Session = Depends(get_db)):
    return document_to_dict(storage.get_document(db, document_id))


@router.put("/documents/{document_id}", tags=["documents"])
def update_document(document_id: int, body: DocumentUpdate, db: Session = Depends(get_db)):
    """Édition manuelle : crée une nouvelle version (l'ancienne est conservée) puis régénère PDF/DOCX."""
    doc = storage.get_document(db, document_id)
    offer = storage.offer_payload(storage.get_offer(db, doc.job_id)) if doc.job_id else {"id": None, "title": ""}
    if doc.kind == "cover_letter":
        if body.text is None:
            raise ValidationError("Le texte de la lettre est requis")
        content = text_to_letter(body.text, doc.content or {})
        files = ai.render_letter_files(content, doc.candidate_id, offer)
        text = letter_to_text(content)
    else:
        if body.content is None:
            raise ValidationError("Le contenu structuré du CV est requis")
        content = {**(doc.content or {}), **body.content}
        if (doc.content or {}).get("generator") == "source_cv":
            from uuid import uuid4
            from smartjob_ai.documents.source_cv import adapt_source

            old = doc.content
            edits = content.get("edits")
            if not isinstance(edits, list) or len(edits) != len(old["edits"]):
                raise ValidationError("Les passages doivent correspondre aux passages du document.")
            reviewed = {}
            for previous, revised in zip(old["edits"], edits):
                if not isinstance(revised, dict) or any(revised.get(k) != previous[k] for k in ("zone", "before")):
                    raise ValidationError("Le passage source ne peut pas être déplacé.")
                if revised.get("applied"):
                    value = revised.get("after")
                    if not isinstance(value, str) or not value.strip() or len(value) > 2000 or "\n" in value:
                        raise ValidationError("Reformulation invalide.")
                    reviewed[(previous["zone"], previous["before"])] = [value.strip()]
            original = ai._safe_path(str(Path(get_settings().uploads_dir) / old["source_upload"]))
            target = ai._doc_dir(doc.candidate_id, doc.job_id) / uuid4().hex / (old["filename"] + original.suffix.lower())
            content, files = adapt_source(original, target, {**offer, "_reviewed": reviewed})
            applied = {(x["zone"], x["before"]): x["after"] for x in content["edits"] if x["applied"]}
            if any(applied.get(key) != value[0] for key,value in reviewed.items()):
                import shutil
                shutil.rmtree(target.parent)
                raise ValidationError("Cette reformulation ne peut pas être insérée dans sa zone d’origine.")
            content.update(source_upload=original.name, candidate=old.get("candidate"))
        elif (doc.content or {}).get("generator") == "pdf_original":
            from uuid import uuid4
            from smartjob_ai.documents.layout_pdf import write_targeted_pdf

            if any(content.get(key) != value for key, value in (doc.content or {}).items() if key != "summary") or set(content) - set(doc.content):
                raise ValidationError("Seule la phrase d’objectif est modifiable dans ce PDF.")
            if not isinstance(content.get("summary"), str):
                raise ValidationError("Une phrase d’objectif est requise.")
            original = ai._safe_path(str(Path(get_settings().uploads_dir) / doc.content["source_upload"]))
            folder = ai._doc_dir(doc.candidate_id, doc.job_id) / uuid4().hex
            target = folder / Path(doc.files["pdf"]).name
            content["summary"] = write_targeted_pdf(original, target, offer.get("title"), override=content["summary"])
            files = {"pdf": str(target)}
        else:
            files = ai.render_cv_files(content, doc.candidate_id, offer)
        text = content.get("summary", "")
    new = storage.save_document(db, candidate_id=doc.candidate_id, job_id=doc.job_id, kind=doc.kind,
                                title=doc.title, content=content, text=text, files=files,
                                generator=f"{doc.generator} + édition utilisateur", actor="user")
    app = db.scalar(select(Application).where(Application.candidate_id == doc.candidate_id,
                                              Application.job_id == doc.job_id)) if doc.job_id else None
    if app is not None:
        if doc.kind == "cover_letter":
            app.letter_document_id = new.id
        else:
            app.cv_document_id = new.id
    return document_to_dict(new)


@router.post("/documents/{document_id}/validate", tags=["documents"])
def validate_document(document_id: int, db: Session = Depends(get_db)):
    doc = storage.get_document(db, document_id)
    doc.status = "validated"
    storage.log_operation(db, "document.validated", actor="user", entity="document", entity_id=document_id)
    return document_to_dict(doc, with_content=False)


@router.get("/documents/{document_id}/download", tags=["documents"])
def download_document(document_id: int, format: str = Query("pdf", pattern="^(pdf|docx|txt)$"),
                      db: Session = Depends(get_db)):
    doc = storage.get_document(db, document_id)
    path = (doc.files or {}).get(format)
    if not path or not Path(path).exists():
        raise NotFoundError(f"Fichier {format.upper()} introuvable pour ce document")
    media = "application/pdf" if format == "pdf" else \
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if format == "txt":
        media = "text/plain"
    return FileResponse(path, media_type=media, filename=Path(path).name)


# ------------------------------------------------------------- candidatures
@router.get("/applications", tags=["applications"])
def list_apps(candidate_id: int | None = None, status: str | None = None, db: Session = Depends(get_db)):
    attempts = {row.application_id: row for row in db.scalars(select(SubmissionAttempt))}
    return [{**application_to_dict(a),
             "delivery_state": attempts[a.id].state if a.id in attempts else None}
            for a in applications.list_applications(db, candidate_id, status)]


@router.post("/applications", tags=["applications"])
def create_app(body: ApplicationCreate, db: Session = Depends(get_db)):
    m = storage.get_match(db, body.candidate_id, body.job_id)
    app = applications.upsert_application(db, candidate_id=body.candidate_id, job_id=body.job_id,
                                          match_score=m.score if m else None, status=body.status,
                                          note=body.note or "Offre sauvegardée par l'utilisateur")
    return application_to_dict(app)


@router.post("/applications/deliver", tags=["applications"], status_code=202)
def deliver_apps(body: DeliveryRequest, db: Session = Depends(get_db)):
    if not body.approved:
        raise ValidationError("Confirmez la sélection de dossiers avant le dépôt.")
    items = {item.application_id: item.model_dump() for item in body.items}
    if not all(item["approved"] for item in items.values()):
        raise ValidationError("Chaque dossier doit être explicitement approuvé.")
    return workflow_to_dict(workflows.start_workflow(db, "deliver", {"approved_items": list(items.values())}))


@router.get("/applications/{application_id}", tags=["applications"])
def get_app(application_id: int, db: Session = Depends(get_db)):
    a = applications.get_application(db, application_id)
    match = storage.get_match(db, a.candidate_id, a.job_id)
    return {**application_to_dict(a), "events": [event_to_dict(e) for e in a.events],
            "job": job_to_dict(a.job),
            "match": match_to_dict(match, with_job=False) if match else None,
            "submission": submissions.application_channel(a)}


@router.post("/applications/{application_id}/handoff", tags=["applications"])
def create_handoff(application_id: int, body: SubmissionApproval, db: Session = Depends(get_db)):
    app = applications.get_application(db, application_id)
    attempt = db.get(SubmissionAttempt, application_id)
    if attempt:
        raise ValidationError("Une tentative existe déjà pour ce dossier. Consultez son résultat avant tout dépôt.")
    return submissions.prepare_handoff(db, app, body.model_dump())


@router.patch("/applications/{application_id}/status", tags=["applications"])
def change_app_status(application_id: int, body: StatusChange, db: Session = Depends(get_db)):
    attempt = db.get(SubmissionAttempt, application_id)
    if attempt and attempt.state == "sending":
        raise ValidationError("Le canal d’envoi traite encore ce dossier.")
    a = applications.change_status(db, application_id, body.status, note=body.note,
                                   confirm_submission=body.confirm_submission, channel=body.channel)
    return application_to_dict(a)


@router.patch("/applications/{application_id}/notes", tags=["applications"])
def update_notes(application_id: int, body: NotesUpdate, db: Session = Depends(get_db)):
    a = applications.get_application(db, application_id)
    a.notes = body.notes
    return application_to_dict(a)


# ------------------------------------------------------ historique & réglages
@router.get("/history", tags=["ui"])
def history(limit: int = 200, workflow_id: str | None = None, db: Session = Depends(get_db)):
    q = select(OperationLog)
    if workflow_id:
        q = q.where(OperationLog.workflow_id == workflow_id)
    return [log_to_dict(l) for l in db.scalars(q.order_by(OperationLog.created_at.desc()).limit(limit)).all()]


@router.get("/settings", tags=["settings"])
def get_app_settings(db: Session = Depends(get_db)):
    return app_settings.get_all(db)


@router.put("/settings/{key}", tags=["settings"])
def put_app_settings(key: str, body: dict, db: Session = Depends(get_db)):
    return app_settings.update(db, key, body)


@router.get("/meta", tags=["ui"])
def meta():
    return {"statuses": {s.value: STATUS_LABELS[s] for s in ApplicationStatus},
            "job_sources": list(PROVIDERS), "workflow_kinds": workflows.WORKFLOW_KINDS}
