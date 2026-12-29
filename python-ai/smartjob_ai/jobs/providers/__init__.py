"""Registre des connecteurs d'offres d'emploi."""
from .additional_sources import InriaProvider, JobicyProvider, PoleDigitalProvider
from .authenticated_apis import AdzunaProvider, FranceTravailProvider
from .discovery_apis import ApifyProvider, JSearchProvider
from .base import JobProvider
from .job_boards import HimalayasProvider, JoobleProvider
from .career_boards import AshbyProvider, GreenhouseProvider, LeverProvider, SmartRecruitersProvider
from .web_search import WebSearchProvider
from .local_files import DemoProvider, LocalFilesProvider
from .public_apis import ArbeitnowProvider, RemotiveProvider, TheMuseProvider

PROVIDERS: dict[str, type[JobProvider]] = {
    p.name: p
    for p in (PoleDigitalProvider, InriaProvider, JobicyProvider, ApifyProvider, JSearchProvider, RemotiveProvider, ArbeitnowProvider, TheMuseProvider, JoobleProvider, HimalayasProvider, AdzunaProvider, FranceTravailProvider,
              GreenhouseProvider, LeverProvider, AshbyProvider, SmartRecruitersProvider, WebSearchProvider, LocalFilesProvider, DemoProvider)
}


def get_provider(name: str, **kwargs) -> JobProvider:
    try:
        return PROVIDERS[name](**kwargs)
    except KeyError as exc:
        raise KeyError(f"Source d'offres inconnue : {name} (disponibles : {', '.join(PROVIDERS)})") from exc


__all__ = ["PROVIDERS", "get_provider", "JobProvider"]
