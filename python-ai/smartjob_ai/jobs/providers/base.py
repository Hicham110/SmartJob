"""Classe de base des connecteurs d'offres et client HTTP partagé (timeouts, retries, robots.txt)."""
from __future__ import annotations

import logging
import urllib.robotparser
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from smartjob_config import get_settings
from smartjob_config.exceptions import ExternalServiceError

from ..models import JobOfferData, SearchCriteria

logger = logging.getLogger(__name__)


def build_session() -> requests.Session:
    settings = get_settings()
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=0.8, respect_retry_after_header=False, status_forcelist=(500, 502, 503, 504),
                  allowed_methods=("GET", "POST"))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.mount("http://", HTTPAdapter(max_retries=retry))
    session.headers.update({"User-Agent": settings.http_user_agent, "Accept": "application/json, text/html;q=0.9"})
    return session


@lru_cache(maxsize=64)
def _robots_for(base: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    try:
        resp = build_session().get(f"{base}/robots.txt", timeout=get_settings().http_timeout)
        if resp.status_code >= 400:
            return None  # pas de robots.txt : pas de restriction déclarée
        rp.parse(resp.text.splitlines())
        return rp
    except requests.RequestException as exc:
        raise ExternalServiceError(f"robots.txt inaccessible pour {base} : {exc}") from exc


def is_allowed_by_robots(url: str) -> bool:
    parsed = urlparse(url)
    rp = _robots_for(f"{parsed.scheme}://{parsed.netloc}")
    return True if rp is None else rp.can_fetch(get_settings().http_user_agent, url)


def parse_datetime(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    s = str(value).strip().replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            dt = datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


class JobProvider(ABC):
    """Un connecteur interroge une source et retourne des offres normalisées."""

    name: str = "base"
    requires_credentials: bool = False
    description: str = ""

    def __init__(self, session: requests.Session | None = None):
        self.session = session or build_session()
        self.settings = get_settings()

    def is_configured(self) -> bool:
        return True

    @abstractmethod
    def search(self, criteria: SearchCriteria) -> list[JobOfferData]:
        ...

    def _get_json(self, url: str, *, timeout: int | None = None, **kwargs):
        try:
            resp = self.session.get(url, timeout=timeout or self.settings.http_timeout, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            status = exc.response.status_code if exc.response is not None else None
            reason = f"HTTP {status}" if status else type(exc).__name__
            raise ExternalServiceError(f"{self.name} : requête échouée ({reason})") from exc
        except ValueError as exc:
            raise ExternalServiceError(f"{self.name} : réponse JSON invalide", details={"url": url}) from exc

    def info(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "requires_credentials": self.requires_credentials,
            "configured": self.is_configured(),
        }
