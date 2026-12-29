"""Application FastAPI SmartJob : point de jonction entre Streamlit, JADE et les modules IA.

Lancement : ``uvicorn smartjob_backend.main:app`` (voir scripts/start_backend.sh).
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from smartjob_config import get_settings, setup_logging
from smartjob_config.exceptions import SmartJobError
from smartjob_db import get_engine, init_db

from .api import internal, public
from .react_ui import install_ui

logger = logging.getLogger("smartjob.backend")


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_dir, "backend.log")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        init_db()
        logger.info("Backend SmartJob prêt (base : %s)", settings.database_url.split("@")[-1])
        yield

    app = FastAPI(
        lifespan=lifespan,
        title="SmartJob API",
        version="1.0.0",
        description="Backend IA et stockage de SmartJob. Les workflows sont exécutés par le système "
                    "multi-agents JADE ; ce service expose les modules IA et la persistance PostgreSQL.",
    )

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:8])
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - start) * 1000
        if request.url.path != "/health":
            logger.info("%s %s %s → %d (%.0f ms)", request_id, request.method, request.url.path,
                        response.status_code, elapsed)
        response.headers["X-Request-ID"] = request_id
        return response

    # ---- gestion centralisée des exceptions --------------------------------
    @app.exception_handler(SmartJobError)
    async def smartjob_error(_: Request, exc: SmartJobError):
        level = logging.ERROR if exc.status_code >= 500 else logging.WARNING
        logger.log(level, "%s : %s", exc.code, exc.message)
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": "validation_error", "message": "Requête invalide",
                                                      "details": {"errors": exc.errors()}},)

    @app.exception_handler(IntegrityError)
    async def integrity_error(_: Request, exc: IntegrityError):
        logger.warning("Contrainte d'intégrité : %s", exc.orig)
        return JSONResponse(status_code=409, content={"error": "conflict", "message": "Conflit de données",
                                                      "details": {"db": str(exc.orig)[:300]}})

    @app.exception_handler(SQLAlchemyError)
    async def db_error(_: Request, exc: SQLAlchemyError):
        logger.exception("Erreur base de données")
        return JSONResponse(status_code=503, content={"error": "database_error",
                                                      "message": "Base de données indisponible ou erreur SQL",
                                                      "details": {"type": type(exc).__name__}})

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"error": "http_error", "message": exc.detail,
                                                                  "details": {}})

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        logger.exception("Erreur inattendue")
        return JSONResponse(status_code=500, content={"error": "internal_error",
                                                      "message": f"Erreur interne : {type(exc).__name__}",
                                                      "details": {"message": str(exc)[:300]}})

    @app.get("/health", tags=["system"])
    def health():
        db_ok = True
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except SQLAlchemyError:
            db_ok = False
        return {"status": "ok" if db_ok else "degraded", "database": db_ok, "service": "smartjob-backend"}

    app.include_router(internal.router)
    app.include_router(public.router)
    install_ui(app)
    return app


app = create_app()
