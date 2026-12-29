"""Authentification par jeton partagé (en-tête ``X-SmartJob-Token``).

Les services tournent en local ; le jeton empêche qu'un autre processus de la
machine ou du réseau pilote l'API sans connaître la configuration ``.env``.
"""
from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, status

from smartjob_config import get_settings


def require_token(x_smartjob_token: str | None = Header(default=None)) -> None:
    expected = get_settings().backend_api_token
    if not x_smartjob_token or not hmac.compare_digest(x_smartjob_token, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Jeton X-SmartJob-Token invalide")
