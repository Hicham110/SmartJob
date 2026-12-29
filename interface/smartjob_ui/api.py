"""Client HTTP de l'API SmartJob utilisé par l'interface Streamlit."""
from __future__ import annotations

import time
from typing import Any

import httpx

from smartjob_config import get_settings


class APIError(Exception):
    def __init__(self, message: str, status: int | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.details = details or {}


class SmartJobAPI:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 60):
        s = get_settings()
        self.base_url = (base_url or f"http://{s.backend_host}:{s.backend_port}").rstrip("/")
        self.token = token or s.backend_api_token
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs) -> Any:
        headers = {"X-SmartJob-Token": self.token}
        try:
            resp = httpx.request(method, self.base_url + path, headers=headers, timeout=self.timeout, **kwargs)
        except httpx.HTTPError as exc:
            raise APIError(f"Backend injoignable ({self.base_url}) : démarrez SmartJob depuis le terminal") from exc
        if resp.status_code >= 400:
            try:
                body = resp.json()
                raise APIError(body.get("message", resp.text), resp.status_code, body.get("details"))
            except ValueError:
                raise APIError(f"Erreur HTTP {resp.status_code}", resp.status_code) from None
        if resp.headers.get("content-type", "").startswith("application/json"):
            return resp.json()
        return resp.content

    def get(self, path: str, **params) -> Any:
        return self._request("GET", path, params={k: v for k, v in params.items() if v is not None})

    def post(self, path: str, json: dict | None = None, **kwargs) -> Any:
        return self._request("POST", path, json=json, **kwargs)

    def put(self, path: str, json: dict) -> Any:
        return self._request("PUT", path, json=json)

    def patch(self, path: str, json: dict) -> Any:
        return self._request("PATCH", path, json=json)

    def delete(self, path: str) -> Any:
        return self._request("DELETE", path)

    # ------------------------------------------------------------ raccourcis
    def health(self) -> bool:
        try:
            return httpx.get(self.base_url + "/health", timeout=3).status_code == 200
        except httpx.HTTPError:
            return False

    def upload_cv(self, name: str, data: bytes) -> dict:
        return self._request("POST", "/api/cv/upload", files={"file": (name, data)})

    def start_workflow(self, kind: str, **payload) -> dict:
        return self.post("/api/workflows", {"kind": kind, **{k: v for k, v in payload.items() if v is not None}})

    def wait_workflow(self, workflow_id: str, on_update=None, timeout: float = 900) -> dict:
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            wf = self.get(f"/api/workflows/{workflow_id}")
            if on_update and (last is None or len(wf.get("steps", [])) != len(last.get("steps", []))
                              or wf["status"] != last["status"]):
                on_update(wf)
            last = wf
            if wf["status"] in ("succeeded", "failed"):
                return wf
            time.sleep(0.7)
        raise APIError("Le workflow n'est pas terminé dans le délai imparti (il continue en arrière-plan)")

    def download(self, document_id: int, fmt: str) -> bytes:
        return self._request("GET", f"/api/documents/{document_id}/download", params={"format": fmt})
