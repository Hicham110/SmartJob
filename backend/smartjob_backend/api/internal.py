"""Endpoints internes appelés par les agents JADE.

* ``/ai/*``      : calculs IA sans état (analyse CV, recherche, matching, génération) ;
* ``/storage/*`` : persistance, utilisée exclusivement par le StorageAgent.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from smartjob_config.exceptions import SmartJobError, ValidationError
from smartjob_db import get_db

from ..security import require_token
from ..serializers import candidate_to_dict, match_to_dict
from ..services import submissions, ai, applications, delivery, storage

router = APIRouter(dependencies=[Depends(require_token)])


# ------------------------------------------------------------------ modèles
class ParseCVRequest(BaseModel):
    file_path: str


class SearchRequest(BaseModel):
    criteria: dict = Field(default_factory=dict)


class ImportOfferRequest(BaseModel):
    url: str
    use_browser: bool = False


class MatchRequest(BaseModel):
    profile: dict
    offers: list[dict]
    preferences: dict | None = None
    weights: dict | None = None


class GenerateRequest(BaseModel):
    profile: dict
    offer: dict
    match: dict | None = None
    candidate_id: int | None = None
    llm: dict | None = None
    tone: str = "professionnel"
    language: str | None = None
    motivation: str | None = None


class SaveCandidateRequest(BaseModel):
    profile: dict
    candidate_id: int | None = None
    source_filename: str | None = None
    source_path: str | None = None
    raw_text: str | None = None
    extraction_method: str | None = None
    workflow_id: str | None = None
    actor: str = "StorageAgent"


class SaveOffersRequest(BaseModel):
    offers: list[dict]
    workflow_id: str | None = None


class GetOffersRequest(BaseModel):
    job_ids: list[int] | None = None
    limit: int = 300


class SaveMatchesRequest(BaseModel):
    candidate_id: int
    matches: list[dict]
    workflow_id: str | None = None


class SaveDocumentRequest(BaseModel):
    candidate_id: int
    job_id: int | None = None
    kind: str
    title: str = ""
    content: dict = Field(default_factory=dict)
    text: str = ""
    files: dict = Field(default_factory=dict)
    generator: str | None = None
    workflow_id: str | None = None


class PrepareApplicationsRequest(BaseModel):
    candidate_id: int
    items: list[dict]
    workflow_id: str | None = None


class WorkflowUpdate(BaseModel):
    status: str | None = None
    current_step: str | None = None
    candidate_id: int | None = None
    step_event: dict | None = None
    result: dict | None = None
    error: str | None = None


class AgentMessages(BaseModel):
    messages: list[dict]


class LogRequest(BaseModel):
    actor: str
    action: str
    entity: str | None = None
    entity_id: str | None = None
    details: dict = Field(default_factory=dict)
    workflow_id: str | None = None


# ------------------------------------------------------------------- IA
@router.post("/ai/cv/parse", tags=["ai"])
def ai_parse_cv(req: ParseCVRequest):
    return ai.parse_cv(req.file_path)


@router.post("/ai/jobs/search", tags=["ai"])
def ai_search(req: SearchRequest):
    return ai.search_jobs(req.criteria)


@router.post("/ai/jobs/import", tags=["ai"])
def ai_import(req: ImportOfferRequest):
    return ai.import_offer(req.url, req.use_browser)


@router.post("/ai/match", tags=["ai"])
def ai_match(req: MatchRequest):
    return {"matches": ai.match(req.profile, req.offers, req.preferences, req.weights)}


@router.post("/ai/cv/adapt", tags=["ai"])
def ai_adapt(req: GenerateRequest, db: Session = Depends(get_db)):
    candidate = storage.get_candidate(db, req.candidate_id) if req.candidate_id else None
    return ai.adapt_cv(req.profile, req.offer, req.match, req.candidate_id, req.llm, candidate.source_path if candidate else None,
                       candidate.raw_text if candidate else "")


@router.post("/ai/letters/generate", tags=["ai"])
def ai_letter(req: GenerateRequest):
    return ai.generate_letter(req.profile, req.offer, req.match, req.candidate_id, req.llm, req.tone,
                              req.language, req.motivation)


# -------------------------------------------------------------- stockage
@router.post("/storage/candidates", tags=["storage"])
def st_save_candidate(req: SaveCandidateRequest, db: Session = Depends(get_db)):
    c = storage.save_candidate(db, req.profile, candidate_id=req.candidate_id, source_filename=req.source_filename,
                               source_path=req.source_path, raw_text=req.raw_text,
                               extraction_method=req.extraction_method, actor=req.actor,
                               workflow_id=req.workflow_id)
    return {"candidate_id": c.id, "full_name": c.full_name}


@router.get("/storage/candidates/{candidate_id}", tags=["storage"])
def st_get_candidate(candidate_id: int, db: Session = Depends(get_db)):
    return candidate_to_dict(storage.get_candidate(db, candidate_id))


@router.post("/storage/offers", tags=["storage"])
def st_save_offers(req: SaveOffersRequest, db: Session = Depends(get_db)):
    return storage.save_offers(db, req.offers, workflow_id=req.workflow_id, actor="StorageAgent")


@router.post("/storage/offers/get", tags=["storage"])
def st_get_offers(req: GetOffersRequest, db: Session = Depends(get_db)):
    if req.job_ids:
        rows = storage.get_offers(db, req.job_ids)
    else:
        from sqlalchemy import select

        from smartjob_db.models import JobOffer

        rows = db.scalars(select(JobOffer).order_by(JobOffer.created_at.desc()).limit(req.limit)).all()
    return {"offers": [
        {**storage.offer_payload(j), "submission": submissions.offer_channel(j)} for j in rows
    ]}


@router.post("/storage/matches", tags=["storage"])
def st_save_matches(req: SaveMatchesRequest, db: Session = Depends(get_db)):
    return {"saved": storage.save_matches(db, req.candidate_id, req.matches, workflow_id=req.workflow_id,
                                          actor="StorageAgent")}


@router.get("/storage/matches/{candidate_id}/{job_id}", tags=["storage"])
def st_get_match(candidate_id: int, job_id: int, db: Session = Depends(get_db)):
    m = storage.get_match(db, candidate_id, job_id)
    return {"match": match_to_dict(m, with_job=False) if m else None}


@router.post("/storage/documents", tags=["storage"])
def st_save_document(req: SaveDocumentRequest, db: Session = Depends(get_db)):
    doc = storage.save_document(db, candidate_id=req.candidate_id, job_id=req.job_id, kind=req.kind,
                                title=req.title, content=req.content, text=req.text, files=req.files,
                                generator=req.generator, actor="StorageAgent", workflow_id=req.workflow_id)
    if req.workflow_id:
        step = "ADAPT_CV" if req.kind == "cv" else "COVER_LETTER"
        storage.update_workflow(db, req.workflow_id, {"step_event": {
            "step": step, "status": "progress",
            "agent": "CVAdaptationAgent" if req.kind == "cv" else "CoverLetterAgent",
            "summary": {"job_id": req.job_id},
        }})
    return {"document_id": doc.id, "version": doc.version}


@router.post("/storage/applications/prepare", tags=["storage"])
def st_prepare_applications(req: PrepareApplicationsRequest, db: Session = Depends(get_db)):
    ids = []
    for item in req.items:
        app = applications.upsert_application(
            db, candidate_id=req.candidate_id, job_id=int(item["job_id"]), match_score=item.get("match_score"),
            cv_document_id=item.get("cv_document_id"), letter_document_id=item.get("letter_document_id"),
            status=item.get("status"), actor="ApplicationAgent", note=item.get("note", ""),
            workflow_id=req.workflow_id, submission=item.get("submission"))
        ids.append(app.id)
    return {"application_ids": ids}


@router.post("/storage/workflows/{workflow_id}", tags=["storage"])
def st_update_workflow(workflow_id: str, req: WorkflowUpdate, db: Session = Depends(get_db)):
    w = storage.update_workflow(db, workflow_id, req.model_dump(exclude_none=True))
    return {"id": w.id, "status": w.status}


@router.post("/storage/agent-messages", tags=["storage"])
def st_agent_messages(req: AgentMessages, db: Session = Depends(get_db)):
    return {"saved": storage.save_agent_messages(db, req.messages)}


@router.post("/storage/logs", tags=["storage"])
def st_log(req: LogRequest, db: Session = Depends(get_db)):
    storage.log_operation(db, req.action, actor=req.actor, entity=req.entity, entity_id=req.entity_id,
                          details=req.details, workflow_id=req.workflow_id)
    return {"ok": True}


@router.post("/submission/approved/{workflow_id}", tags=["submission"])
def send_approved(workflow_id: str, db: Session = Depends(get_db)):
    run = storage.get_workflow(db, workflow_id)
    if run.kind != "deliver":
        raise ValidationError("Ce workflow n’autorise aucun dépôt.")
    results = {}
    for item in (run.params or {}).get("approved_items", []):
        application_id = item["application_id"]
        try:
            result = delivery.deliver_one(db, application_id, item)
            result.pop("draft", None)
            results[application_id] = result
        except SmartJobError as exc:
            db.rollback()
            results[application_id] = {"state": "failed", "message": exc.message}
    return {"deliveries": results}
