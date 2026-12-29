"""Hiérarchie d'exceptions métier commune à tous les modules Python."""
from __future__ import annotations


class SmartJobError(Exception):
    """Erreur métier de base. ``code`` est exposé dans les réponses HTTP."""

    status_code: int = 500
    code: str = "smartjob_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, "details": self.details}


class ValidationError(SmartJobError):
    status_code = 422
    code = "validation_error"


class NotFoundError(SmartJobError):
    status_code = 404
    code = "not_found"


class DocumentExtractionError(SmartJobError):
    status_code = 422
    code = "document_extraction_error"


class UnsupportedFormatError(SmartJobError):
    status_code = 415
    code = "unsupported_format"


class ExternalServiceError(SmartJobError):
    status_code = 502
    code = "external_service_error"


class ConfigurationError(SmartJobError):
    status_code = 500
    code = "configuration_error"


class ConsentRequiredError(SmartJobError):
    """Levée quand une action externe est tentée sans validation explicite."""

    status_code = 409
    code = "consent_required"


class AgentPlatformError(SmartJobError):
    status_code = 503
    code = "agent_platform_unavailable"
