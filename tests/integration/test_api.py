"""Intégration FastAPI + PostgreSQL : endpoints IA, stockage, workflows, documents, candidatures."""
from __future__ import annotations


def test_health_and_auth(client):
    assert client.get("/health").json()["database"] is True
    assert client.get("/api/dashboard", headers={"X-SmartJob-Token": "wrong"}).status_code == 401


def test_upload_and_parse_cv(client, fixtures_dir):
    bad = client.post("/api/cv/upload", files={"file": ("cv.odt", b"x")})
    assert bad.status_code == 415 and bad.json()["error"] == "unsupported_format"
    with open(fixtures_dir / "cv_camille_martin.docx", "rb") as fh:
        up = client.post("/api/cv/upload", files={"file": ("cv.docx", fh.read())}).json()
    parsed = client.post("/ai/cv/parse", json={"file_path": up["upload_path"]}).json()
    assert parsed["profile"]["personal"]["full_name"] == "Camille Martin"
    assert parsed["extraction"]["method"] == "docx" and parsed["source_filename"] == "cv.docx"
    forbidden = client.post("/ai/cv/parse", json={"file_path": "/etc/hosts"})
    assert forbidden.status_code == 422


def test_offers_are_deduplicated_by_fingerprint(client, stored, demo_offers):
    again = client.post("/storage/offers", json={"offers": demo_offers[:3]}).json()
    assert again["created"] == 0 and again["updated"] == 3
    assert again["job_ids"] == stored["job_ids"][:3]


def test_matches_and_dashboard(client, stored):
    cid = stored["candidate_id"]
    ranked = client.get("/api/matches", params={"candidate_id": cid}).json()
    assert len(ranked) == len(stored["job_ids"])
    assert ranked[0]["score"] >= ranked[-1]["score"] and ranked[0]["job"]["title"]
    dash = client.get("/api/dashboard", params={"candidate_id": cid}).json()
    assert dash["matches"] == len(ranked) and dash["avg_match_score"] > 0 and len(dash["top_matches"]) == 5


def test_ai_generation_and_document_versions(client, stored, profile):
    cid = stored["candidate_id"]
    offer = stored["offers"][0]
    gen = client.post("/ai/letters/generate", json={"profile": profile, "offer": offer, "candidate_id": cid}).json()
    assert gen["letter"]["grounding"]["ok"] and set(gen["files"]) == {"pdf", "docx"}
    doc = client.post("/storage/documents", json={
        "candidate_id": cid, "job_id": offer["id"], "kind": "cover_letter", "title": "Lettre",
        "content": gen["letter"], "text": gen["letter"]["text"], "files": gen["files"], "generator": "rules"}).json()
    assert doc["version"] == 1
    edited = gen["letter"]["text"].replace("Madame, Monsieur,", "Madame, Monsieur,\n\nTexte ajouté à la main.", 1)
    v2 = client.put(f"/api/documents/{doc['document_id']}", json={"text": edited}).json()
    assert v2["version"] == 2 and "Texte ajouté à la main." in v2["text"]
    pdf = client.get(f"/api/documents/{v2['id']}/download", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.post(f"/api/documents/{v2['id']}/validate").json()["status"] == "validated"

    adapted = client.post("/ai/cv/adapt", json={"profile": profile, "offer": offer, "candidate_id": cid}).json()
    assert adapted["adapted"]["grounding"]["ok"]


def test_application_lifecycle_requires_explicit_consent(client, stored):
    cid, job = stored["candidate_id"], stored["job_ids"][1]
    app = client.post("/api/applications", json={"candidate_id": cid, "job_id": job}).json()
    assert app["status"] == "to_review" and app["match_score"] is not None
    aid = app["id"]
    illegal = client.patch(f"/api/applications/{aid}/status", json={"status": "accepted"})
    assert illegal.status_code == 422
    assert client.patch(f"/api/applications/{aid}/status", json={"status": "to_apply"}).json()["status"] == "to_apply"
    no_consent = client.patch(f"/api/applications/{aid}/status", json={"status": "sent"})
    assert no_consent.status_code == 409 and no_consent.json()["error"] == "consent_required"
    sent = client.patch(f"/api/applications/{aid}/status",
                        json={"status": "sent", "confirm_submission": True, "channel": "site carrière"}).json()
    assert sent["status"] == "sent" and sent["user_confirmed_at"] and sent["submission_channel"] == "site carrière"
    client.patch(f"/api/applications/{aid}/status", json={"status": "interview", "note": "RDV mardi"})
    detail = client.get(f"/api/applications/{aid}").json()
    assert [e["to_status"] for e in detail["events"]] == ["to_review", "to_apply", "sent", "interview"]
    history = client.get("/api/history").json()
    assert any(h["action"] == "application.status_changed" for h in history)


def test_agents_cannot_mark_application_as_sent(client, stored):
    resp = client.post("/storage/applications/prepare", json={
        "candidate_id": stored["candidate_id"], "items": [{"job_id": stored["job_ids"][2], "status": "sent"}]})
    assert resp.status_code == 422


def test_workflow_delegation_to_jade(client, stored, submitted):
    cid = stored["candidate_id"]
    client.put(f"/api/candidates/{cid}/criteria", json={"keywords": "data, IA", "cities": ["Lyon"],
                                                        "contract_types": ["CDI"]})
    client.put("/api/settings/matching", json={"top_n": 4, "min_score": 65})
    wf = client.post("/api/workflows", json={"kind": "search", "candidate_id": cid})
    assert wf.status_code == 202 and wf.json()["status"] == "running"
    wid, kind, params = submitted[-1]
    assert kind == "search" and params["criteria"]["keywords"] == ["data", "IA"]
    assert params["top_n"] == 4 and params["min_score"] == 65 and params["preferences"]["cities"] == ["Lyon"]
    # progression écrite par le StorageAgent
    client.post(f"/storage/workflows/{wid}", json={"step_event": {"step": "SEARCH_JOBS", "status": "completed"},
                                                    "current_step": "MATCH"})
    client.post("/storage/agent-messages", json={"messages": [{"workflow_id": wid, "sender": "ManagerAgent",
                                                               "receiver": "JobSearchAgent", "performative": "REQUEST",
                                                               "action": "search-jobs"}]})
    client.post(f"/storage/workflows/{wid}", json={"status": "succeeded", "result": {"summary": {"ok": 1}}})
    got = client.get(f"/api/workflows/{wid}").json()
    assert got["status"] == "succeeded" and got["finished_at"] and len(got["messages"]) == 1
    assert got["steps"][0]["step"] == "SEARCH_JOBS"


def test_workflow_validation_and_unavailable_platform(client, stored):
    assert client.post("/api/workflows", json={"kind": "documents", "candidate_id": stored["candidate_id"]}
                       ).status_code == 422
    assert client.post("/api/workflows", json={"kind": "teleport"}).status_code == 422
    # pas de passerelle simulée : la plateforme JADE (port de test inutilisé) est injoignable
    import os

    from smartjob_config import get_settings

    get_settings().jade_gateway_url = "http://127.0.0.1:1"
    resp = client.post("/api/workflows", json={"kind": "match", "candidate_id": stored["candidate_id"]})
    assert resp.status_code == 503 and resp.json()["error"] == "agent_platform_unavailable"
    failed = client.get("/api/workflows").json()[0]
    assert failed["status"] == "failed" and "JADE" in failed["error"]
    get_settings().jade_gateway_url = os.environ.get("JADE_GATEWAY_URL", "http://127.0.0.1:8090")


def test_settings_validation(client):
    assert client.put("/api/settings/llm", json={"provider": "inconnu"}).status_code == 422
    assert client.put("/api/settings/matching", json={"weights": {"skills": -1}}).status_code == 422
    ok = client.put("/api/settings/llm", json={"provider": "template", "tone": "sobre"}).json()
    assert ok["tone"] == "sobre"
    s = client.get("/api/settings").json()
    assert "anthropic" in s["llm"]["available_providers"] and "demo" in s["search"]["available_sources"]
    assert "api_key" not in str(s["llm"])


def test_candidate_update_and_criteria(client, stored, profile):
    cid = stored["candidate_id"]
    edited = {**profile, "headline": "Ingénieure IA"}
    assert client.put(f"/api/candidates/{cid}", json={"profile": edited}).json()["headline"] == "Ingénieure IA"
    crit = client.get(f"/api/candidates/{cid}/criteria").json()
    assert crit["cities"] == ["Lyon"]


def test_submission_handoff_requires_current_approval(client, stored):
    import base64
    from email import policy
    from email.parser import BytesParser

    from smartjob_config import get_settings

    candidate_id = stored["candidate_id"]
    address = "recruiting@example.com"
    job_id = client.post("/storage/offers", json={"offers": [{
        "title": "Data Engineer", "source": "local", "fingerprint": "submission-integration",
        "raw": {"application_email": address},
    }]}).json()["job_ids"][0]
    app = client.post("/api/applications", json={"candidate_id": candidate_id, "job_id": job_id}).json()
    assert app["status"] == "to_review"
    documents = {}
    for kind, key in (("cv", "cv_document_id"), ("cover_letter", "letter_document_id")):
        file = get_settings().documents_dir / f"{kind}-handoff.pdf"
        file.write_bytes(b"%PDF-test-" + kind.encode())
        response = client.post("/storage/documents", json={
            "candidate_id": candidate_id, "job_id": job_id, "kind": kind, "title": kind,
            "content": {}, "text": kind, "files": {"pdf": str(file)}, "generator": "test",
        })
        documents[key] = response.json()["document_id"]

    offers = client.post("/storage/offers/get", json={"job_ids": [job_id]}).json()["offers"]
    channel = offers[0]["submission"]
    assert channel == {"method": "email", "destination": address}
    prepared = client.post("/storage/applications/prepare", json={
        "candidate_id": candidate_id, "items": [{
            "job_id": job_id, "status": "to_apply", "submission": channel, **documents,
        }],
    })
    assert prepared.json()["application_ids"] == [app["id"]]
    base = f"/api/applications/{app['id']}"
    assert client.get(base).json()["status"] == "to_apply"
    assert client.patch(base + "/status", json={
        "status": "sent", "confirm_submission": True, "channel": "email",
    }).status_code == 409
    approval = {**documents, **channel}
    assert client.post(base + "/handoff", json=approval).status_code == 409
    assert client.post(base + "/handoff", json={
        **approval, "approved": True, "destination": "changed@example.com",
    }).status_code == 422

    result = client.post(base + "/handoff", json={**approval, "approved": True})
    assert result.status_code == 200
    message = BytesParser(policy=policy.default).parsebytes(base64.b64decode(result.json()["draft"]))
    assert str(message["To"]) == address
    assert {att.get_filename() for att in message.iter_attachments()} == {"CV.pdf", "Lettre.pdf"}
    assert client.get(base).json()["status"] == "to_apply"
    assert client.patch(base + "/status", json={
        "status": "sent", "confirm_submission": True, "channel": "email",
    }).json()["status"] == "sent"


def test_approved_delivery_uses_mock_email_transport_once(client, stored, submitted, monkeypatch):
    from smartjob_backend.services import delivery
    from smartjob_config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "candidate@example.com")
    deliveries = []
    monkeypatch.setattr(delivery, "_smtp", deliveries.append)
    candidate_id = stored["candidate_id"]
    job_id = client.post("/storage/offers", json={"offers": [{
        "title": "Ingénierie des données", "source": "local", "fingerprint": "mocked-send",
        "raw": {"application_email": "recruiting@example.com"},
    }]}).json()["job_ids"][0]

    documents = {}
    for kind, field in (("cv", "cv_document_id"), ("cover_letter", "letter_document_id")):
        file = settings.documents_dir / f"delivery-{kind}.pdf"
        file.write_bytes(b"%PDF-fake")
        documents[field] = client.post("/storage/documents", json={
            "candidate_id": candidate_id, "job_id": job_id, "kind": kind, "title": kind,
            "content": {}, "text": kind, "files": {"pdf": str(file)}, "generator": "test",
        }).json()["document_id"]
    plan = {"method": "email", "destination": "recruiting@example.com"}
    aid = client.post("/storage/applications/prepare", json={
        "candidate_id": candidate_id,
        "items": [{"job_id": job_id, "status": "to_apply", "submission": plan, **documents}],
    }).json()["application_ids"][0]
    payload = {"items": [{"application_id": aid, "approved": True, **plan, **documents}]}
    assert client.post("/api/applications/deliver", json=payload).status_code == 422
    assert not deliveries
    res = client.post("/api/applications/deliver", json={**payload, "approved": True})
    assert res.status_code == 202
    identifier = res.json()["id"]
    assert submitted[-1][1] == "deliver"
    path = f"/submission/approved/{identifier}"
    assert client.post(path).json()["deliveries"][str(aid)]["state"] == "sent"
    assert client.post(path).json()["deliveries"][str(aid)]["state"] == "sent"
    assert len(deliveries) == 1
    assert client.get(f"/api/applications/{aid}").json()["status"] == "sent"
