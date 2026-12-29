"""Client HTTP de la passerelle du système multi-agents JADE (jade-mas)."""
from __future__ import annotations

import httpx

from smartjob_config import get_settings
from smartjob_config.exceptions import AgentPlatformError


def _headers() -> dict:
    return {"X-SmartJob-Token": get_settings().jade_gateway_token}


def submit_workflow(workflow_id: str, kind: str, params: dict) -> dict:
    url = get_settings().jade_gateway_url.rstrip("/") + "/workflows"
    try:
        resp = httpx.post(url, json={"workflow_id": workflow_id, "kind": kind, "params": params},
                          headers=_headers(), timeout=10)
    except httpx.HTTPError as exc:
        raise AgentPlatformError(
            "La plateforme multi-agents JADE est injoignable. Vérifiez le journal logs/jade.out",
            details={"url": url, "error": str(exc)}) from exc
    if resp.status_code >= 400:
        raise AgentPlatformError(f"La passerelle JADE a refusé le workflow (HTTP {resp.status_code})",
                                 details={"body": resp.text[:500]})
    return resp.json()


def platform_status() -> dict:
    url = get_settings().jade_gateway_url.rstrip("/")
    try:
        resp = httpx.get(url + "/agents", headers=_headers(), timeout=5)
        resp.raise_for_status()
        return {"online": True, **resp.json()}
    except (httpx.HTTPError, ValueError) as exc:
        return {"online": False, "error": str(exc), "url": url}
