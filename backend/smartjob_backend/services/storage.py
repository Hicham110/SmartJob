"""Persistance : candidats, critères, offres, résultats de matching, documents, journaux."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from smartjob_config.exceptions import NotFoundError, ValidationError
from smartjob_db.models import (
    AgentMessage,
    Candidate,
    GeneratedDocument,
    JobOffer,
    MatchResult,
    OperationLog,
    SearchCriteria,
    WorkflowRun,
    utcnow,
)


def log_operation(db: Session, action: str, *, actor: str = "system", entity: str | None = None,
                  entity_id=None, details: dict | None = None, workflow_id: str | None = None) -> None:
    db.add(OperationLog(actor=actor, action=action, entity=entity,
                        entity_id=str(entity_id) if entity_id is not None else None,
                        details=details or {}, workflow_id=workflow_id))


# ------------------------------------------------------------------ candidats
def get_candidate(db: Session, candidate_id: int) -> Candidate:
    c = db.get(Candidate, candidate_id)
    if c is None:
        raise NotFoundError(f"Candidat {candidate_id} introuvable")
    return c


def save_candidate(db: Session, profile: dict, *, candidate_id: int | None = None, source_filename: str | None = None,
                   source_path: str | None = None, raw_text: str | None = None,
                   extraction_method: str | None = None, actor: str = "system",
                   workflow_id: str | None = None) -> Candidate:
    personal = profile.get("personal") or {}
    if candidate_id:
        c = get_candidate(db, candidate_id)
    else:
        c = None
        if personal.get("email"):
            c = db.scalar(select(Candidate).where(Candidate.email == personal["email"]))
        if c is None:
            c = Candidate()
            db.add(c)
    c.full_name = personal.get("full_name")
    c.email = personal.get("email")
    c.phone = personal.get("phone")
    c.location = personal.get("location")
    c.headline = profile.get("headline")
    c.summary = profile.get("summary")
    c.language = (profile.get("derived") or {}).get("language")
    c.profile = profile
    if raw_text is not None:
        c.raw_text = raw_text
    if source_filename:
        c.source_filename = source_filename
    if source_path:
        c.source_path = source_path
    if extraction_method:
        c.extraction_method = extraction_method
    db.flush()
    log_operation(db, "candidate.saved", actor=actor, entity="candidate", entity_id=c.id,
                  details={"name": c.full_name, "skills": len(profile.get("skills", {}).get("technical", []))},
                  workflow_id=workflow_id)
    return c


def get_or_create_criteria(db: Session, candidate_id: int) -> SearchCriteria:
    get_candidate(db, candidate_id)
    s = db.scalar(select(SearchCriteria).where(SearchCriteria.candidate_id == candidate_id)
                  .order_by(SearchCriteria.id))
    if s is None:
        s = SearchCriteria(candidate_id=candidate_id, keywords=[], technologies=[], countries=[], cities=[],
                           companies=[], contract_types=[], sources=[])
        db.add(s)
        db.flush()
    return s


def update_criteria(db: Session, candidate_id: int, data: dict) -> SearchCriteria:
    s = get_or_create_criteria(db, candidate_id)
    list_fields = ("keywords", "technologies", "countries", "cities", "companies", "contract_types", "sources")
    for f in list_fields:
        if f in data:
            v = data[f]
            if isinstance(v, str):
                v = [x.strip() for x in v.split(",") if x.strip()]
            setattr(s, f, list(v or []))
    if "domain" in data:
        s.domain = data["domain"] or None
    if data.get("name"):
        s.name = data["name"]
    if "remote_only" in data:
        s.remote_only = bool(data["remote_only"])
    if "max_age_days" in data:
        s.max_age_days = int(data["max_age_days"]) if data["max_age_days"] else None
    db.flush()
    log_operation(db, "criteria.updated", actor="user", entity="candidate", entity_id=candidate_id)
    return s


# --------------------------------------------------------------------- offres
def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def save_offers(db: Session, offers: list[dict], *, workflow_id: str | None = None,
                actor: str = "system") -> dict:
    """Insère les offres nouvelles ; une offre déjà connue (même empreinte) est mise à jour."""
    ids, created, updated = [], 0, 0
    fingerprint_to_id = {}
    for o in offers:
        if not o.get("title") or not o.get("fingerprint"):
            raise ValidationError("Offre invalide : intitulé et empreinte requis")
        job = db.scalar(select(JobOffer).where(JobOffer.fingerprint == o["fingerprint"]))
        if job is None:
            job = JobOffer(fingerprint=o["fingerprint"])
            db.add(job)
            created += 1
        else:
            updated += 1
        job.source = o.get("source", "unknown")
        job.external_id = o.get("external_id")
        job.title = o["title"][:300]
        job.company = (o.get("company") or None) and str(o["company"])[:200]
        job.location = o.get("location")
        job.city = o.get("city")
        job.country = o.get("country")
        job.contract_type = o.get("contract_type")
        job.remote = bool(o.get("remote"))
        job.description = o.get("description") or ""
        job.requirements = o.get("requirements") or []
        job.skills = o.get("skills") or []
        job.url = o.get("url")
        job.salary = o.get("salary")
        job.published_at = _parse_dt(o.get("published_at"))
        job.raw = {"analysis": o.get("analysis") or {}, "tags": o.get("tags") or [], "source_raw": o.get("raw") or {}}
        db.flush()
        ids.append(job.id)
        fingerprint_to_id[o["fingerprint"]] = job.id
    log_operation(db, "offers.saved", actor=actor, entity="job_offer",
                  details={"created": created, "updated": updated}, workflow_id=workflow_id)
    return {"job_ids": ids, "created": created, "updated": updated, "fingerprint_to_id": fingerprint_to_id}


def get_offer(db: Session, job_id: int) -> JobOffer:
    j = db.get(JobOffer, job_id)
    if j is None:
        raise NotFoundError(f"Offre {job_id} introuvable")
    return j


def offer_payload(j: JobOffer) -> dict:
    """Représentation attendue par les modules IA."""
    return {
        "id": j.id, "source": j.source, "title": j.title, "company": j.company, "location": j.location,
        "city": j.city, "country": j.country, "contract_type": j.contract_type, "remote": j.remote,
        "description": j.description, "requirements": j.requirements, "skills": j.skills, "url": j.url,
        "fingerprint": j.fingerprint, "analysis": (j.raw or {}).get("analysis", {}),
        "published_at": j.published_at.isoformat() if j.published_at else None,
    }


def get_offers(db: Session, job_ids: list[int]) -> list[JobOffer]:
    if not job_ids:
        return []
    rows = db.scalars(select(JobOffer).where(JobOffer.id.in_(job_ids))).all()
    order = {jid: i for i, jid in enumerate(job_ids)}
    return sorted(rows, key=lambda j: order.get(j.id, 0))


# ------------------------------------------------------------------- matching
def save_matches(db: Session, candidate_id: int, matches: list[dict], *, workflow_id: str | None = None,
                 actor: str = "system") -> int:
    get_candidate(db, candidate_id)
    count = 0
    for m in matches:
        job_id = m.get("job_id")
        if job_id is None:
            continue
        row = db.scalar(select(MatchResult).where(MatchResult.candidate_id == candidate_id,
                                                  MatchResult.job_id == job_id))
        if row is None:
            row = MatchResult(candidate_id=candidate_id, job_id=job_id)
            db.add(row)
        row.score = float(m["score"])
        row.rank = m.get("rank")
        row.breakdown = m.get("breakdown") or {}
        row.matched_skills = m.get("matched_skills") or []
        row.missing_skills = m.get("missing_skills") or []
        row.explanation = m.get("explanation") or ""
        row.workflow_id = workflow_id
        count += 1
    db.flush()
    log_operation(db, "matches.saved", actor=actor, entity="candidate", entity_id=candidate_id,
                  details={"count": count}, workflow_id=workflow_id)
    return count


def get_match(db: Session, candidate_id: int, job_id: int) -> MatchResult | None:
    return db.scalar(select(MatchResult).where(MatchResult.candidate_id == candidate_id,
                                               MatchResult.job_id == job_id))


def list_matches(db: Session, candidate_id: int, min_score: float = 0, limit: int = 200) -> list[MatchResult]:
    return list(db.scalars(
        select(MatchResult).where(MatchResult.candidate_id == candidate_id, MatchResult.score >= min_score)
        .order_by(MatchResult.score.desc()).limit(limit)).all())


# ------------------------------------------------------------------ documents
def save_document(db: Session, *, candidate_id: int, job_id: int | None, kind: str, title: str, content: dict,
                  text: str, files: dict, generator: str | None, actor: str = "system",
                  workflow_id: str | None = None) -> GeneratedDocument:
    if kind not in ("cv", "cover_letter"):
        raise ValidationError("Type de document inconnu")
    previous = db.scalar(select(GeneratedDocument).where(
        GeneratedDocument.candidate_id == candidate_id, GeneratedDocument.job_id == job_id,
        GeneratedDocument.kind == kind).order_by(GeneratedDocument.version.desc()))
    doc = GeneratedDocument(candidate_id=candidate_id, job_id=job_id, kind=kind, title=title, content=content,
                            text=text, files=files, generator=generator, status="draft",
                            version=(previous.version + 1) if previous else 1)
    db.add(doc)
    db.flush()
    log_operation(db, f"document.{kind}.generated", actor=actor, entity="document", entity_id=doc.id,
                  details={"job_id": job_id, "version": doc.version, "generator": generator},
                  workflow_id=workflow_id)
    return doc


def get_document(db: Session, document_id: int) -> GeneratedDocument:
    d = db.get(GeneratedDocument, document_id)
    if d is None:
        raise NotFoundError(f"Document {document_id} introuvable")
    return d


# ------------------------------------------------------------------ workflows
def get_workflow(db: Session, workflow_id: str) -> WorkflowRun:
    w = db.get(WorkflowRun, workflow_id)
    if w is None:
        raise NotFoundError(f"Workflow {workflow_id} introuvable")
    return w


def update_workflow(db: Session, workflow_id: str, data: dict) -> WorkflowRun:
    w = get_workflow(db, workflow_id)
    if data.get("status"):
        w.status = data["status"]
    if "current_step" in data:
        w.current_step = data["current_step"]
    if data.get("candidate_id"):
        w.candidate_id = int(data["candidate_id"])
    if data.get("step_event"):
        w.steps = list(w.steps or []) + [{**data["step_event"], "at": utcnow().isoformat()}]
    if data.get("result"):
        w.result = {**(w.result or {}), **data["result"]}
    if "error" in data and data["error"]:
        w.error = data["error"]
    if w.status in ("succeeded", "failed"):
        w.finished_at = utcnow()
        log_operation(db, f"workflow.{w.status}", actor="ManagerAgent", entity="workflow", entity_id=w.id,
                      details={"kind": w.kind, "error": w.error}, workflow_id=w.id)
    db.flush()
    return w


def save_agent_messages(db: Session, messages: list[dict]) -> int:
    for m in messages:
        db.add(AgentMessage(
            workflow_id=m.get("workflow_id"), sender=m.get("sender", "?")[:100],
            receiver=m.get("receiver", "?")[:100], performative=m.get("performative", "?")[:30],
            conversation_id=(m.get("conversation_id") or "")[:100], ontology=m.get("ontology"),
            action=m.get("action"), summary=(m.get("summary") or "")[:2000],
            sent_at=_parse_dt(m.get("sent_at")) or utcnow(),
        ))
    db.flush()
    return len(messages)
