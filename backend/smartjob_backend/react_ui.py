"""Interface React et accès navigateur aux routes locales utilisées par le parcours CV."""
from __future__ import annotations

import hmac
import re
import secrets
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from smartjob_config import PROJECT_ROOT, get_settings

COOKIE = "smartjob_ui"
DIST = PROJECT_ROOT / "interface-react" / "dist"

UI_ROUTES = {
    "GET": re.compile(
        r"/api/(?:candidates|workflows/(?:latest-search|[a-f0-9]{32}(?:/matches)?)|applications(?:/\d+)?|documents/\d+(?:/download)?)"
    ),
    "POST": re.compile(r"/api/(?:cv/upload|workflows|applications/(?:\d+/handoff|deliver))"),
    "PATCH": re.compile(r"/api/applications/\d+/(?:status|notes)"),
}


def is_local(request: Request) -> bool:
    peer = request.client
    try:
        host = urlsplit("//" + request.headers.get("host", "")).hostname
    except ValueError:
        return False
    return bool(peer and peer.host in {"127.0.0.1", "::1"}
                and host in {"127.0.0.1", "localhost", "::1"})


def require_ui_or_token(request: Request, x_smartjob_token: str | None = Header(default=None)) -> None:
    expected = get_settings().backend_api_token
    if x_smartjob_token and hmac.compare_digest(x_smartjob_token.encode(), expected.encode()):
        return
    routes = UI_ROUTES.get(request.method)
    cookie = request.cookies.get(COOKIE, "")
    origin = request.headers.get("origin")
    same_origin = f"{request.url.scheme}://{request.headers.get('host')}"
    browser_allowed = (
        is_local(request)
        and routes is not None and routes.fullmatch(request.url.path)
        and request.headers.get("x-smartjob-ui") == "1"
        and request.headers.get("sec-fetch-site", "same-origin") == "same-origin"
        and (origin == same_origin or (origin is None and request.method == "GET"))
        and hmac.compare_digest(cookie.encode(), request.app.state.ui_session.encode())
    )
    if not browser_allowed:
        raise HTTPException(status_code=401, detail="Session SmartJob invalide. Rechargez la page.")


def install_ui(app: FastAPI) -> None:
    app.state.ui_session = secrets.token_urlsafe(32)
    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="react_assets")

    @app.get("/", include_in_schema=False)
    def index(request: Request):
        if not is_local(request):
            raise HTTPException(status_code=403, detail="Interface réservée à cet ordinateur.")
        if not (DIST / "index.html").is_file():
            raise HTTPException(status_code=503, detail="Interface React manquante dans interface-react/dist.")
        response = FileResponse(DIST / "index.html", headers={"Cache-Control": "no-store"})
        response.set_cookie(COOKIE, app.state.ui_session, httponly=True, samesite="strict", path="/api")
        return response
