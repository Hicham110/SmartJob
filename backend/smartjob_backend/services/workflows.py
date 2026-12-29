"""Création des workflows et délégation de leur exécution au ManagerAgent JADE.

Le backend ne fait qu'enregistrer la demande puis la transmettre à la passerelle
JADE : l'enchaînement des étapes, la coordination des agents, la gestion des
erreurs et la mise à jour de l'état sont assurés par le système multi-agents.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from smartjob_config import get_settings
from smartjob_config.exceptions import AgentPlatformError, ValidationError
from smartjob_db.models import WorkflowRun, utcnow

from smartjob_ai.jobs.manual import validate_manual_offer

from . import app_settings, jade_client
from .storage import get_candidate, get_or_create_criteria, log_operation

WORKFLOW_KINDS = {
    "deliver": "Dépôt des dossiers approuvés",
    "full": "Workflow complet : analyse CV → recherche → matching → CV adaptés → lettres → candidatures",
    "analyze_cv": "Analyse d'un CV importé",
    "search": "Recherche d'offres puis matching",
    "match": "Matching du profil avec les offres enregistrées",
    "documents": "CV adaptés + lettres + préparation des candidatures pour des offres choisies",
    "adapt_cv": "CV adapté pour des offres choisies",
    "cover_letter": "Lettres de motivation pour des offres choisies",
    "import_offer": "Import d'une offre depuis son URL puis matching",
}


def _criteria_dict(db: Session, candidate_id: int) -> dict:
    c = get_or_create_criteria(db, candidate_id)
    return {"keywords": c.keywords, "technologies": c.technologies, "domain": c.domain, "countries": c.countries,
            "cities": c.cities, "companies": c.companies, "contract_types": c.contract_types,
            "remote_only": c.remote_only, "max_age_days": c.max_age_days, "sources": c.sources}


def build_params(db: Session, kind: str, payload: dict) -> dict:
    if kind not in WORKFLOW_KINDS:
        raise ValidationError(f"Type de workflow inconnu : {kind}", details={"kinds": list(WORKFLOW_KINDS)})
    settings = app_settings.get_all(db)
    params = {k: v for k, v in payload.items() if v not in (None, "", [])}
    candidate_id = params.get("candidate_id")
    if kind == "deliver":
        if not params.get("approved_items"):
            raise ValidationError("Le dépôt exige une sélection explicitement approuvée.")
        return {"approved_items": params["approved_items"]}
    if candidate_id:
        get_candidate(db, int(candidate_id))
    if kind in ("full", "analyze_cv") and not params.get("upload_path") and not candidate_id:
        raise ValidationError("Un CV importé (upload_path) ou un candidat existant est requis")
    if kind in ("search", "match", "documents", "adapt_cv", "cover_letter") and not candidate_id:
        raise ValidationError("candidate_id requis pour ce workflow")
    if kind in ("documents", "adapt_cv", "cover_letter") and not params.get("job_ids"):
        raise ValidationError("job_ids requis : sélectionnez au moins une offre")
    if kind == "import_offer" and not params.get("url"):
        raise ValidationError("url requise")
    criteria = dict(params.get("criteria") or (_criteria_dict(db, int(candidate_id)) if candidate_id else {}))
    if "manual_offer" in criteria:
        criteria["manual_offer"] = validate_manual_offer(criteria["manual_offer"])
    search_settings = settings["search"]
    if criteria.get("real_only"):
        criteria.pop("sources", None)
    elif not criteria.get("sources") and search_settings.get("sources"):
        criteria["sources"] = search_settings["sources"]
    criteria.setdefault("limit_per_source", search_settings.get("limit_per_source", 50))
    if kind == "full" and criteria.get("real_only"):
        params["match_target"] = get_settings().search_target
    params["criteria"] = criteria
    params.setdefault("preferences", {"cities": criteria.get("cities", []),
                                      "contract_types": criteria.get("contract_types", []),
                                      "remote_only": criteria.get("remote_only", False)})
    m = settings["matching"]
    params.setdefault("top_n", 0 if kind == "full" else m.get("top_n", 3))
    params.setdefault("min_score", m.get("min_score", 50.0))
    params.setdefault("weights", m.get("weights"))
    params.setdefault("llm", app_settings.llm_overrides(db))
    params.setdefault("tone", settings["llm"].get("tone") or "professionnel")
    if params.get("job_ids"):
        params["job_ids"] = [int(x) for x in params["job_ids"]]
    if candidate_id:
        params["candidate_id"] = int(candidate_id)
    return params


def start_workflow(db: Session, kind: str, payload: dict, actor: str = "user") -> WorkflowRun:
    params = build_params(db, kind, payload)
    run = WorkflowRun(kind=kind, status="pending", candidate_id=params.get("candidate_id"), params=params,
                      steps=[], result={})
    db.add(run)
    db.flush()
    log_operation(db, "workflow.requested", actor=actor, entity="workflow", entity_id=run.id,
                  details={"kind": kind}, workflow_id=run.id)
    db.commit()  # l'agent ManagerAgent doit voir la ligne avant de la mettre à jour
    try:
        jade_client.submit_workflow(run.id, kind, params)
    except AgentPlatformError as exc:
        run.status = "failed"
        run.error = exc.message
        run.finished_at = utcnow()
        db.commit()
        raise
    db.query(WorkflowRun).filter(WorkflowRun.id == run.id, WorkflowRun.status == "pending").update(
        {"status": "running"}, synchronize_session=False)
    db.commit()
    db.refresh(run)
    return run


def list_workflows(db: Session, limit: int = 30, candidate_id: int | None = None) -> list[WorkflowRun]:
    q = select(WorkflowRun)
    if candidate_id:
        q = q.where(WorkflowRun.candidate_id == candidate_id)
    return list(db.scalars(q.order_by(WorkflowRun.started_at.desc()).limit(limit)).all())
