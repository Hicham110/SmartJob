"""Fixtures d'intégration : base PostgreSQL de test recréée, client FastAPI, passerelle JADE simulée."""
from __future__ import annotations

import os

import pytest
from sqlalchemy.exc import OperationalError


@pytest.fixture(scope="session")
def engine():
    from smartjob_config import reset_settings_cache
    from smartjob_db import session as db_session
    from smartjob_db.models import Base

    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    reset_settings_cache()
    eng = db_session.configure(os.environ["TEST_DATABASE_URL"])
    try:
        with eng.connect():
            pass
    except OperationalError as exc:
        pytest.skip(f"PostgreSQL de test indisponible : {exc.orig}")
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def client(engine):
    from fastapi.testclient import TestClient

    from smartjob_backend.main import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-SmartJob-Token": "test-token"})
        yield c


@pytest.fixture()
def submitted(monkeypatch):
    """Remplace l'appel à la passerelle JADE et mémorise les workflows transmis."""
    from smartjob_backend.services import jade_client

    calls = []
    monkeypatch.setattr(jade_client, "submit_workflow",
                        lambda wid, kind, params: calls.append((wid, kind, params)) or {"accepted": True})
    return calls


@pytest.fixture(scope="session")
def stored(client, profile, demo_offers):
    """Jeu de données persisté via les endpoints de stockage (comme le ferait le StorageAgent)."""
    from smartjob_ai.matching.matcher import HybridMatcher

    cid = client.post("/storage/candidates", json={"profile": profile, "source_filename": "cv.pdf"}).json()[
        "candidate_id"]
    saved = client.post("/storage/offers", json={"offers": demo_offers}).json()
    offers = client.post("/storage/offers/get", json={"job_ids": saved["job_ids"]}).json()["offers"]
    matches = HybridMatcher().match(profile, offers)
    client.post("/storage/matches", json={"candidate_id": cid, "matches": matches})
    return {"candidate_id": cid, "job_ids": saved["job_ids"], "offers": offers, "matches": matches}
