"""Configuration centralisée de SmartJob.

Toutes les valeurs sont lues depuis les variables d'environnement ou le fichier
``.env`` situé à la racine du projet (voir ``.env.example``).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Général ---------------------------------------------------------
    app_name: str = "SmartJob"
    environment: str = Field(default="development", alias="SMARTJOB_ENV")
    log_level: str = Field(default="INFO", alias="SMARTJOB_LOG_LEVEL")
    log_dir: Path = Field(default=PROJECT_ROOT / "logs", alias="SMARTJOB_LOG_DIR")

    # --- Base de données ---------------------------------------------------
    database_url: str = Field(
        default="postgresql+psycopg2://smartjob:smartjob@localhost:5432/smartjob",
        alias="DATABASE_URL",
    )

    # --- Services ----------------------------------------------------------
    backend_host: str = Field(default="127.0.0.1", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    jade_gateway_url: str = Field(default="http://127.0.0.1:8090", alias="JADE_GATEWAY_URL")
    jade_gateway_token: str = Field(default="change-me", alias="JADE_GATEWAY_TOKEN")
    backend_api_token: str = Field(default="change-me", alias="BACKEND_API_TOKEN")

    # --- Documents ---------------------------------------------------------
    documents_dir: Path = Field(default=PROJECT_ROOT / "documents" / "generated", alias="DOCUMENTS_DIR")
    uploads_dir: Path = Field(default=PROJECT_ROOT / "documents" / "uploads", alias="UPLOADS_DIR")
    max_upload_mb: int = Field(default=15, alias="MAX_UPLOAD_MB")

    # --- NLP / OCR ---------------------------------------------------------
    spacy_model_fr: str = Field(default="fr_core_news_sm", alias="SPACY_MODEL_FR")
    spacy_model_en: str = Field(default="en_core_web_sm", alias="SPACY_MODEL_EN")
    ocr_enabled: bool = Field(default=True, alias="OCR_ENABLED")
    ocr_languages: str = Field(default="fra+eng", alias="OCR_LANGUAGES")

    # --- Matching ----------------------------------------------------------
    embeddings_enabled: bool = Field(default=True, alias="EMBEDDINGS_ENABLED")
    embeddings_model: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        alias="EMBEDDINGS_MODEL",
    )

    # --- LLM ---------------------------------------------------------------
    llm_provider: str = Field(default="template", alias="LLM_PROVIDER")
    llm_model: str = Field(default="", alias="LLM_MODEL")
    llm_temperature: float = Field(default=0.4, alias="LLM_TEMPERATURE")
    llm_timeout: int = Field(default=90, alias="LLM_TIMEOUT")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    mistral_api_key: str = Field(default="", alias="MISTRAL_API_KEY")
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")

    # --- Sources d'offres ---------------------------------------------------
    job_sources: str = Field(default="pole_digital,inria,jobicy,smartrecruiters,remotive,arbeitnow,themuse,local,greenhouse,lever,ashby,himalayas", alias="JOB_SOURCES")
    greenhouse_boards: str = Field(default="datadog=Datadog,stripe=Stripe", alias="GREENHOUSE_BOARDS")
    lever_boards: str = Field(default="palantir=Palantir", alias="LEVER_BOARDS")
    ashby_boards: str = Field(default="notion=Notion,linear=Linear", alias="ASHBY_BOARDS")
    smartrecruiters_boards: str = Field(
        default="Coface=Coface,Inetum2=Inetum,digitalvirgo=Digital Virgo,Devoteam=Devoteam",
        alias="SMARTRECRUITERS_BOARDS",
    )
    rapidapi_key: str = Field(default="", alias="RAPIDAPI_KEY")
    apify_token: str = Field(default="", alias="APIFY_TOKEN")
    apify_actor_id: str = Field(default="fantastic-jobs/advanced-linkedin-job-search-api", alias="APIFY_ACTOR_ID")
    jooble_api_key: str = Field(default="", alias="JOOBLE_API_KEY")
    himalayas_api_key: str = Field(default="", alias="HIMALAYAS_API_KEY")
    brave_search_api_key: str = Field(default="", alias="BRAVE_SEARCH_API_KEY")
    tavily_api_key: str = Field(default="", alias="TAVILY_API_KEY")
    web_career_hosts: str = Field(default="", alias="WEB_CAREER_HOSTS")
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=465, alias="SMTP_PORT")
    smtp_from: str = Field(default="", alias="SMTP_FROM")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_starttls: bool = Field(default=False, alias="SMTP_STARTTLS")
    greenhouse_submit_keys: str = Field(default="", alias="GREENHOUSE_SUBMIT_KEYS")
    search_target: int = Field(default=20, ge=1, alias="SEARCH_TARGET")
    http_timeout: int = Field(default=20, alias="HTTP_TIMEOUT")
    http_user_agent: str = Field(
        default="SmartJobBot/1.0 (+https://github.com/smartjob; recherche d'emploi personnelle)",
        alias="HTTP_USER_AGENT",
    )
    adzuna_app_id: str = Field(default="", alias="ADZUNA_APP_ID")
    adzuna_app_key: str = Field(default="", alias="ADZUNA_APP_KEY")
    france_travail_client_id: str = Field(default="", alias="FRANCE_TRAVAIL_CLIENT_ID")
    france_travail_client_secret: str = Field(default="", alias="FRANCE_TRAVAIL_CLIENT_SECRET")
    local_jobs_dir: Path = Field(default=PROJECT_ROOT / "data" / "jobs", alias="LOCAL_JOBS_DIR")

    @property
    def enabled_job_sources(self) -> list[str]:
        return [s.strip().lower() for s in self.job_sources.split(",") if s.strip()]

    def ensure_dirs(self) -> None:
        for d in (self.log_dir, self.documents_dir, self.uploads_dir, self.local_jobs_dir):
            Path(d).mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings


def reset_settings_cache() -> None:
    """Utilisé par les tests pour recharger la configuration."""
    get_settings.cache_clear()
