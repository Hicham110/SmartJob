"""Conversion des entités ORM en dictionnaires JSON."""
from __future__ import annotations

from datetime import datetime

from smartjob_db.models import (
    STATUS_LABELS,
    AgentMessage,
    Application,
    ApplicationEvent,
    Candidate,
    GeneratedDocument,
    JobOffer,
    MatchResult,
    OperationLog,
    SearchCriteria,
    WorkflowRun,
)


def _dt(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def candidate_to_dict(c: Candidate, with_profile: bool = True) -> dict:
    d = {
        "id": c.id, "full_name": c.full_name, "email": c.email, "phone": c.phone, "location": c.location,
        "headline": c.headline, "summary": c.summary, "language": c.language,
        "source_filename": c.source_filename, "extraction_method": c.extraction_method, "is_active": c.is_active,
        "created_at": _dt(c.created_at), "updated_at": _dt(c.updated_at),
        "skills_count": len((c.profile or {}).get("skills", {}).get("technical", [])),
        "completeness": (c.profile or {}).get("derived", {}).get("completeness"),
    }
    if with_profile:
        d["profile"] = c.profile
    return d


def criteria_to_dict(s: SearchCriteria) -> dict:
    return {
        "id": s.id, "candidate_id": s.candidate_id, "name": s.name, "keywords": s.keywords,
        "technologies": s.technologies, "domain": s.domain, "countries": s.countries, "cities": s.cities,
        "companies": s.companies, "contract_types": s.contract_types, "remote_only": s.remote_only,
        "max_age_days": s.max_age_days, "sources": s.sources, "updated_at": _dt(s.updated_at),
    }


def job_to_dict(j: JobOffer, full: bool = True) -> dict:
    d = {
        "id": j.id, "source": j.source, "external_id": j.external_id, "title": j.title, "company": j.company,
        "location": j.location, "city": j.city, "country": j.country, "contract_type": j.contract_type,
        "remote": j.remote, "url": j.url, "salary": j.salary, "published_at": _dt(j.published_at),
        "skills": j.skills, "is_favorite": j.is_favorite, "fingerprint": j.fingerprint,
        "created_at": _dt(j.created_at),
    }
    analysis = (j.raw or {}).get("analysis", {})
    d["analysis"] = analysis
    if full:
        d["description"] = j.description
        d["requirements"] = j.requirements
    return d


def match_to_dict(m: MatchResult, with_job: bool = True) -> dict:
    d = {
        "id": m.id, "candidate_id": m.candidate_id, "job_id": m.job_id, "score": m.score, "rank": m.rank,
        "matched_skills": m.matched_skills, "missing_skills": m.missing_skills, "explanation": m.explanation,
        "breakdown": m.breakdown, "workflow_id": m.workflow_id, "created_at": _dt(m.created_at),
        "label": (m.breakdown or {}).get("label"),
    }
    if with_job and m.job is not None:
        d["job"] = job_to_dict(m.job, full=False)
    return d


def document_to_dict(doc: GeneratedDocument, with_content: bool = True) -> dict:
    d = {
        "id": doc.id, "candidate_id": doc.candidate_id, "job_id": doc.job_id, "kind": doc.kind, "title": doc.title,
        "status": doc.status, "version": doc.version, "generator": doc.generator,
        "formats": sorted((doc.files or {}).keys()), "created_at": _dt(doc.created_at),
        "updated_at": _dt(doc.updated_at),
    }
    if with_content:
        d["content"] = doc.content
        d["text"] = doc.text
    return d


def application_to_dict(a: Application) -> dict:
    return {
        "id": a.id, "candidate_id": a.candidate_id, "job_id": a.job_id, "status": a.status.value,
        "status_label": STATUS_LABELS[a.status], "match_score": a.match_score,
        "cv_document_id": a.cv_document_id, "letter_document_id": a.letter_document_id, "notes": a.notes,
        "user_confirmed_at": _dt(a.user_confirmed_at), "submitted_at": _dt(a.submitted_at),
        "submission_channel": a.submission_channel, "created_at": _dt(a.created_at),
        "updated_at": _dt(a.updated_at), "job": job_to_dict(a.job, full=False) if a.job else None,
    }


def event_to_dict(e: ApplicationEvent) -> dict:
    return {"id": e.id, "from_status": e.from_status, "to_status": e.to_status, "note": e.note, "actor": e.actor,
            "created_at": _dt(e.created_at)}


def workflow_to_dict(w: WorkflowRun) -> dict:
    return {
        "id": w.id, "kind": w.kind, "candidate_id": w.candidate_id, "status": w.status,
        "current_step": w.current_step, "steps": w.steps, "params": w.params, "result": w.result,
        "error": w.error, "started_at": _dt(w.started_at), "finished_at": _dt(w.finished_at),
    }


def message_to_dict(m: AgentMessage) -> dict:
    return {
        "id": m.id, "workflow_id": m.workflow_id, "sender": m.sender, "receiver": m.receiver,
        "performative": m.performative, "conversation_id": m.conversation_id, "ontology": m.ontology,
        "action": m.action, "summary": m.summary, "sent_at": _dt(m.sent_at),
    }


def log_to_dict(l: OperationLog) -> dict:
    return {"id": l.id, "actor": l.actor, "action": l.action, "entity": l.entity, "entity_id": l.entity_id,
            "details": l.details, "workflow_id": l.workflow_id, "created_at": _dt(l.created_at)}
