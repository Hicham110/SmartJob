"""Test de bout en bout du critère de réussite SmartJob.

Importation du CV → Analyse du profil → Recherche des offres → Matching → Classement →
Adaptation du CV → Génération de la lettre → Sauvegarde → Suivi de candidature.

Prérequis : backend FastAPI et plateforme JADE démarrés (scripts/start_all.sh).
La recherche utilise la source « demo » (offres fictives) pour être reproductible
hors-ligne ; les autres sources fonctionnent de la même manière avec un accès Internet.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
import pytest

BACKEND = os.environ.get("SMARTJOB_BACKEND_URL", "http://127.0.0.1:8000")
TOKEN = os.environ.get("E2E_TOKEN", "change-me")
H = {"X-SmartJob-Token": TOKEN}
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _ready() -> bool:
    try:
        agents = httpx.get(f"{BACKEND}/api/agents", headers=H, timeout=5).json()
        return bool(agents.get("online") and agents.get("ready"))
    except (httpx.HTTPError, ValueError):
        return False


pytestmark = pytest.mark.skipif(not _ready(), reason="Backend et plateforme JADE non démarrés")


def wait(workflow_id: str, timeout: float = 300) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        wf = httpx.get(f"{BACKEND}/api/workflows/{workflow_id}", headers=H, timeout=10).json()
        if wf["status"] in ("succeeded", "failed"):
            return wf
        time.sleep(0.5)
    raise AssertionError("workflow non terminé")


def make_unique_scanned_cv(tmp_path: Path) -> bytes:
    """CV de test scanné avec une adresse unique : chaque exécution crée un candidat isolé."""
    import sys
    import uuid

    sys.path.insert(0, str(FIXTURES))
    import make_fixtures

    tag = uuid.uuid4().hex[:6]
    lines = [l.replace("camille.martin@example.com", f"camille.e2e{tag}@example.com")
             for l in make_fixtures.CV_LINES]
    original = make_fixtures.CV_LINES
    make_fixtures.CV_LINES = lines
    try:
        make_fixtures.make_pdf(tmp_path / "cv.pdf")
        make_fixtures.make_scanned_pdf(tmp_path / "cv.pdf", tmp_path / "cv_scan.pdf")
    finally:
        make_fixtures.CV_LINES = original
    return (tmp_path / "cv_scan.pdf").read_bytes()


def test_complete_workflow_through_jade(tmp_path):
    # 1. Importation du CV (PDF scanné : extraction par OCR)
    up = httpx.post(f"{BACKEND}/api/cv/upload", headers=H,
                    files={"file": ("cv_scan.pdf", make_unique_scanned_cv(tmp_path))}, timeout=60).json()
    # 2→8. Workflow complet coordonné par le ManagerAgent
    wf = httpx.post(f"{BACKEND}/api/workflows", headers=H, timeout=30, json={
        "kind": "full", "upload_path": up["upload_path"], "top_n": 3, "min_score": 60,
        "criteria": {"keywords": ["data", "IA", "NLP", "machine learning"], "countries": ["France"],
                     "sources": ["demo"]}}).json()
    done = wait(wf["id"])
    assert done["status"] == "succeeded", done.get("error")

    completed = [s["step"] for s in done["steps"] if s["status"] == "completed"]
    assert completed == ["ANALYZE_CV", "SEARCH_JOBS", "MATCH", "ADAPT_CV", "COVER_LETTER", "PREPARE_APPLICATIONS"]
    agents = {s["step"]: s.get("agent") for s in done["steps"] if s["status"] == "completed"}
    assert agents == {"ANALYZE_CV": "CVAnalysisAgent", "SEARCH_JOBS": "JobSearchAgent", "MATCH": "MatchingAgent",
                      "ADAPT_CV": "CVAdaptationAgent", "COVER_LETTER": "CoverLetterAgent",
                      "PREPARE_APPLICATIONS": "ApplicationAgent"}
    cid = done["result"]["summary"]["candidate_id"]
    assert done["result"]["analyze_cv"]["extraction_method"] == "pdf-ocr"
    assert done["result"]["search_jobs"]["duplicates_removed"] >= 1

    # Messages ACL réellement échangés (persistés par le StorageAgent)
    time.sleep(2)
    msgs = httpx.get(f"{BACKEND}/api/workflows/{wf['id']}", headers=H).json()["messages"]
    performatives = {m["performative"] for m in msgs}
    assert {"REQUEST", "AGREE", "INFORM"} <= performatives
    assert any(m["sender"] == "MatchingAgent" and m["receiver"] == "StorageAgent" for m in msgs)

    # Classement
    ranking = httpx.get(f"{BACKEND}/api/matches", headers=H, params={"candidate_id": cid}).json()
    scores = [m["score"] for m in ranking]
    assert scores == sorted(scores, reverse=True) and scores[0] >= 80

    # Documents (CV adaptés + lettres) téléchargeables en PDF et DOCX
    docs = httpx.get(f"{BACKEND}/api/documents", headers=H, params={"candidate_id": cid}).json()
    selected = done["result"]["summary"]["selected_job_ids"]
    assert {d["kind"] for d in docs} == {"cv", "cover_letter"} and len(selected) >= 1
    for d in docs[:2]:
        for fmt in ("pdf", "docx"):
            r = httpx.get(f"{BACKEND}/api/documents/{d['id']}/download", headers=H, params={"format": fmt})
            assert r.status_code == 200 and len(r.content) > 1000

    # Sauvegarde + suivi de candidature (envoi soumis à validation explicite)
    apps = httpx.get(f"{BACKEND}/api/applications", headers=H, params={"candidate_id": cid}).json()
    prepared = [a for a in apps if a["job_id"] in selected]
    assert prepared and all(a["status"] == "to_apply" and a["cv_document_id"] and a["letter_document_id"]
                            for a in prepared)
    app_id = prepared[0]["id"]
    refused = httpx.patch(f"{BACKEND}/api/applications/{app_id}/status", headers=H, json={"status": "sent"})
    assert refused.status_code == 409
    ok = httpx.patch(f"{BACKEND}/api/applications/{app_id}/status", headers=H,
                     json={"status": "sent", "confirm_submission": True, "note": "Envoyée via le site"}).json()
    assert ok["status"] == "sent" and ok["user_confirmed_at"]
    ok = httpx.patch(f"{BACKEND}/api/applications/{app_id}/status", headers=H,
                     json={"status": "interview", "note": "Entretien planifié"}).json()
    assert ok["status"] == "interview"

    # Nettoyage : suppression du candidat de test (profil, scores, documents, candidatures)
    assert httpx.delete(f"{BACKEND}/api/candidates/{cid}", headers=H).status_code == 200
