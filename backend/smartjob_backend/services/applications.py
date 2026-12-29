"""Gestion des candidatures : création, préparation, cycle de vie des statuts, historique.

Règle de sécurité : une candidature ne peut passer au statut « Envoyée » qu'avec
une validation explicite de l'utilisateur (``confirm_submission=True``), tracée
dans l'historique. SmartJob n'envoie jamais de candidature à un tiers de lui-même.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from smartjob_config.exceptions import ConsentRequiredError, NotFoundError, ValidationError
from smartjob_db.models import (
    ALLOWED_TRANSITIONS,
    STATUS_LABELS,
    Application,
    ApplicationEvent,
    ApplicationStatus,
    OperationLog,
    SubmissionAttempt,
    SubmissionPlan,
    utcnow,
)

from .submissions import offer_channel
from .storage import get_candidate, get_offer, log_operation


def get_application(db: Session, application_id: int) -> Application:
    a = db.get(Application, application_id)
    if a is None:
        raise NotFoundError(f"Candidature {application_id} introuvable")
    return a


def upsert_application(db: Session, *, candidate_id: int, job_id: int, match_score: float | None = None,
                       cv_document_id: int | None = None, letter_document_id: int | None = None,
                       status: str | None = None, actor: str = "user", note: str = "",
                       workflow_id: str | None = None, submission: dict | None = None) -> Application:
    get_candidate(db, candidate_id)
    job = get_offer(db, job_id)
    app = db.scalar(select(Application).where(Application.candidate_id == candidate_id,
                                              Application.job_id == job_id))
    created = app is None
    if created:
        initial = ApplicationStatus(status) if status else ApplicationStatus.TO_REVIEW
        if initial not in (ApplicationStatus.TO_REVIEW, ApplicationStatus.TO_APPLY):
            raise ValidationError("Une nouvelle candidature commence au statut « À examiner » ou « À postuler »")
        app = Application(candidate_id=candidate_id, job_id=job_id, status=initial, notes="")
        db.add(app)
        db.flush()
        db.add(ApplicationEvent(application_id=app.id, from_status=None, to_status=initial.value,
                                note=note or "Candidature créée", actor=actor))
    if not created and actor == "ApplicationAgent":
        if db.get(SubmissionAttempt, app.id):
            return app
        if app.status not in (ApplicationStatus.TO_REVIEW, ApplicationStatus.TO_APPLY):
            return app
        if status == "to_apply" and app.status == ApplicationStatus.TO_REVIEW:
            app.status = ApplicationStatus.TO_APPLY
            db.add(ApplicationEvent(application_id=app.id, from_status="to_review", to_status="to_apply",
                                    actor=actor, note="Dossier complet préparé"))
    if submission is not None and submission == offer_channel(job):
        if app.submission_plan is None:
            app.submission_plan = SubmissionPlan(**submission)
        else:
            app.submission_plan.method = submission["method"]
            app.submission_plan.destination = submission["destination"]
    if match_score is not None:
        app.match_score = match_score
    if cv_document_id:
        app.cv_document_id = cv_document_id
    if letter_document_id:
        app.letter_document_id = letter_document_id
    db.flush()
    log_operation(db, "application.created" if created else "application.updated", actor=actor,
                  entity="application", entity_id=app.id, details={"job_id": job_id}, workflow_id=workflow_id)
    return app


def change_status(db: Session, application_id: int, new_status: str, *, note: str = "",
                  confirm_submission: bool = False, channel: str | None = None, actor: str = "user") -> Application:
    app = get_application(db, application_id)
    try:
        target = ApplicationStatus(new_status)
    except ValueError as exc:
        raise ValidationError(f"Statut inconnu : {new_status}") from exc
    if target not in ALLOWED_TRANSITIONS[app.status] and target != app.status:
        raise ValidationError(
            f"Transition interdite : {STATUS_LABELS[app.status]} → {STATUS_LABELS[target]}",
            details={"allowed": [s.value for s in ALLOWED_TRANSITIONS[app.status]]})
    if target == ApplicationStatus.SENT:
        if not confirm_submission:
            raise ConsentRequiredError(
                "Validation explicite requise : confirmez que vous avez relu le CV et la lettre et que vous "
                "autorisez l'envoi de cette candidature.")
        if actor != "user":
            raise ConsentRequiredError("Seul l'utilisateur peut valider l'envoi d'une candidature")
        if app.submission_plan:
            plan = app.submission_plan
            reviewed = db.scalars(select(OperationLog.details).where(
                OperationLog.action == "submission.handoff_approved",
                OperationLog.actor == "user",
                OperationLog.entity_id == str(app.id),
            ))
            expected = {"method": plan.method, "destination": plan.destination,
                        "cv_document_id": app.cv_document_id, "letter_document_id": app.letter_document_id}
            if channel != plan.method or not any(item == expected for item in reviewed):
                raise ConsentRequiredError("Validez d’abord le dossier et le canal dans « Relire et postuler ».")
        app.user_confirmed_at = utcnow()
        app.submitted_at = utcnow()
        app.submission_channel = channel or "manuel (via le lien de l'offre)"
    previous = app.status
    app.status = target
    db.add(ApplicationEvent(application_id=app.id, from_status=previous.value, to_status=target.value,
                            note=note, actor=actor))
    db.flush()
    log_operation(db, "application.status_changed", actor=actor, entity="application", entity_id=app.id,
                  details={"from": previous.value, "to": target.value, "confirmed": confirm_submission})
    return app


def list_applications(db: Session, candidate_id: int | None = None, status: str | None = None) -> list[Application]:
    q = select(Application)
    if candidate_id:
        q = q.where(Application.candidate_id == candidate_id)
    if status:
        q = q.where(Application.status == ApplicationStatus(status))
    return list(db.scalars(q.order_by(Application.updated_at.desc())).all())
