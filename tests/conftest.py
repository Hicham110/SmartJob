"""Configuration commune des tests.

* Les chemins des paquets du projet sont ajoutés à ``sys.path``.
* Les tests d'intégration utilisent la base ``TEST_DATABASE_URL`` (PostgreSQL),
  recréée au début de la session, et des dossiers de documents temporaires.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for sub in ("config", "database", "python-ai", "backend", "interface"):
    path = str(ROOT / sub)
    if path not in sys.path:
        sys.path.insert(0, path)

FIXTURES = ROOT / "tests" / "fixtures"
_TMP = Path(tempfile.mkdtemp(prefix="smartjob-tests-"))

# Isolation : dossiers temporaires et base de test, avant tout import des modules du projet
os.environ.setdefault("TEST_DATABASE_URL", "postgresql+psycopg2://smartjob:smartjob@localhost:5432/smartjob_test")
os.environ["DOCUMENTS_DIR"] = str(_TMP / "generated")
os.environ["UPLOADS_DIR"] = str(_TMP / "uploads")
os.environ["LOCAL_JOBS_DIR"] = str(_TMP / "jobs")
os.environ["SMARTJOB_LOG_DIR"] = str(_TMP / "logs")
os.environ["EMBEDDINGS_ENABLED"] = "false"  # tests déterministes et hors-ligne
for key in ("OPENAI_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "BRAVE_SEARCH_API_KEY", "TAVILY_API_KEY", "JOOBLE_API_KEY"):
    os.environ[key] = ""
os.environ["LLM_PROVIDER"] = "template"
os.environ["BACKEND_API_TOKEN"] = "test-token"
os.environ["JADE_GATEWAY_TOKEN"] = "test-token"


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    if not (FIXTURES / "cv_camille_martin.pdf").exists():
        import subprocess

        subprocess.run([sys.executable, str(FIXTURES / "make_fixtures.py")], check=True)
    return FIXTURES


@pytest.fixture(scope="session")
def cv_text(fixtures_dir) -> str:
    from smartjob_ai.cv.extractor import extract_file

    return extract_file(fixtures_dir / "cv_camille_martin.pdf").text


@pytest.fixture(scope="session")
def profile(cv_text) -> dict:
    from smartjob_ai.cv.parser import CVParser

    return CVParser().parse(cv_text)


@pytest.fixture(scope="session")
def demo_offers() -> list[dict]:
    from smartjob_ai.jobs.models import SearchCriteria
    from smartjob_ai.jobs.providers.local_files import DemoProvider
    from smartjob_ai.jobs.search_service import JobSearchService

    return JobSearchService(providers={"demo": DemoProvider()}).search(SearchCriteria())["offers"]


@pytest.fixture(scope="session")
def tmp_root() -> Path:
    return _TMP
