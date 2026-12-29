"""Abstraction des fournisseurs de LLM (changement de fournisseur par configuration).

Fournisseurs : ``anthropic`` (API Messages), ``openai`` (Chat Completions, ou tout
serveur compatible via OPENAI_BASE_URL), ``mistral``, ``ollama`` (local) et
``template`` (aucun appel réseau : la génération est alors entièrement assurée
par les générateurs à base de règles de SmartJob, à partir des seuls faits du CV).
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from smartjob_config import get_settings
from smartjob_config.exceptions import ConfigurationError, ExternalServiceError

logger = logging.getLogger(__name__)


@dataclass
class LLMConfig:
    provider: str
    model: str
    temperature: float = 0.4
    timeout: int = 90
    api_key: str = ""
    base_url: str = ""


class LLMProvider(ABC):
    name = "base"
    default_model = ""
    is_generative = True

    def __init__(self, config: LLMConfig):
        self.config = config
        self.model = config.model or self.default_model

    @abstractmethod
    def generate(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        ...

    def _post(self, url: str, payload: dict, headers: dict) -> dict:
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                resp = client.post(url, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise ExternalServiceError(
                    f"{self.name} : HTTP {resp.status_code}", details={"body": resp.text[:500]})
            return resp.json()
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"{self.name} : appel LLM impossible ({exc})") from exc

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "generative": self.is_generative}


class TemplateProvider(LLMProvider):
    """Aucun modèle génératif : signale aux générateurs d'utiliser leurs règles."""

    name = "template"
    default_model = "rules-v1"
    is_generative = False

    def generate(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        raise ConfigurationError("Le fournisseur 'template' ne génère pas de texte libre")


class AnthropicProvider(LLMProvider):
    name = "anthropic"
    default_model = "claude-sonnet-5-5"

    def generate(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        data = self._post(
            "https://api.anthropic.com/v1/messages",
            {"model": self.model, "max_tokens": max_tokens, "temperature": self.config.temperature,
             "system": system, "messages": [{"role": "user", "content": prompt}]},
            {"x-api-key": self.config.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        )
        return "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")


class OpenAIProvider(LLMProvider):
    name = "openai"
    default_model = "gpt-4o-mini"

    def generate(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        base = (self.config.base_url or "https://api.openai.com/v1").rstrip("/")
        token_field = "max_completion_tokens" if base == "https://api.groq.com/openai/v1" else "max_tokens"
        data = self._post(
            f"{base}/chat/completions",
            {"model": self.model, "temperature": self.config.temperature, token_field: max_tokens,
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]},
            {"Authorization": f"Bearer {self.config.api_key}"},
        )
        return data["choices"][0]["message"]["content"]


class MistralProvider(OpenAIProvider):
    name = "mistral"
    default_model = "mistral-small-latest"

    def generate(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        self.config.base_url = "https://api.mistral.ai/v1"
        return super().generate(system, prompt, max_tokens)


class OllamaProvider(LLMProvider):
    name = "ollama"
    default_model = "llama3.1"

    def generate(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        base = (self.config.base_url or "http://localhost:11434").rstrip("/")
        data = self._post(
            f"{base}/api/chat",
            {"model": self.model, "stream": False, "options": {"temperature": self.config.temperature,
                                                                 "num_predict": max_tokens},
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]},
            {},
        )
        return data.get("message", {}).get("content", "")


PROVIDERS: dict[str, type[LLMProvider]] = {
    p.name: p for p in (TemplateProvider, AnthropicProvider, OpenAIProvider, MistralProvider, OllamaProvider)
}


def build_config(overrides: dict | None = None) -> LLMConfig:
    s = get_settings()
    o = {k: v for k, v in (overrides or {}).items() if v not in (None, "")}
    provider = (o.get("provider") or s.llm_provider or "template").lower()
    keys = {"anthropic": s.anthropic_api_key, "openai": s.openai_api_key, "mistral": s.mistral_api_key}
    urls = {"openai": s.openai_base_url, "ollama": s.ollama_base_url}
    return LLMConfig(
        provider=provider,
        model=o.get("model") or s.llm_model,
        temperature=float(o.get("temperature", s.llm_temperature)),
        timeout=int(o.get("timeout", s.llm_timeout)),
        api_key=o.get("api_key") or keys.get(provider, ""),
        base_url=o.get("base_url") or urls.get(provider, ""),
    )


def get_llm(overrides: dict | None = None) -> LLMProvider:
    config = build_config(overrides)
    if config.provider not in PROVIDERS:
        raise ConfigurationError(f"Fournisseur LLM inconnu : {config.provider} ({', '.join(PROVIDERS)})")
    if config.provider in ("anthropic", "openai", "mistral") and not config.api_key:
        raise ConfigurationError(f"Clé API manquante pour {config.provider} (voir .env.example)")
    return PROVIDERS[config.provider](config)
