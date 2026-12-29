"""Recherche d'offres : analyse, filtres, doublons, connecteurs (réponses d'API enregistrées)."""
from datetime import datetime, timedelta, timezone

import pytest
from smartjob_config.exceptions import ConfigurationError, ExternalServiceError

from smartjob_ai.jobs.analyzer import analyze_offer
from smartjob_ai.jobs.models import JobOfferData, SearchCriteria, normalize_contract
from smartjob_ai.jobs.providers.authenticated_apis import AdzunaProvider, FranceTravailProvider
from smartjob_ai.jobs.providers.base import JobProvider
from smartjob_ai.jobs.providers.public_apis import ArbeitnowProvider, RemotiveProvider, TheMuseProvider
from smartjob_ai.jobs.providers.web_page import parse_job_page
from smartjob_ai.jobs.search_service import JobSearchService


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code, self.text = payload, status, str(payload)

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []
        self.headers = {}

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.payloads.pop(0) if self.payloads else {})

    post = get


def offer(title, company="ACME", city="Lyon", description="Python", **kw):
    return JobOfferData(source="test", title=title, company=company, city=city, location=f"{city}, France",
                        description=description, **kw)


# ----------------------------------------------------------------- analyse
def test_offer_analysis_sections():
    o = analyze_offer(offer("Data Scientist", description="""Missions
• Construire des modèles

Profil recherché
• 3 ans d'expérience minimum en Python et SQL
• Bac+3 à Bac+5 en statistiques
• Anglais courant

Un plus
• Kubernetes"""))
    a = o.analysis
    assert set(a["required_skills"]) >= {"Python", "SQL"}
    assert a["nice_to_have_skills"] == ["Kubernetes"]
    assert a["required_years"] == 3 and a["required_education_level"] == 3
    assert a["required_languages"] == ["Anglais"]
    assert a["missions"] == ["Construire des modèles"]


def test_contract_normalization():
    assert normalize_contract("full_time") == "CDI"
    assert normalize_contract("Stage de fin d'études") == "Stage PFE"
    assert normalize_contract("contrat d'apprentissage") == "Alternance"
    assert normalize_contract("mise en place d'un pipeline") is None


# ---------------------------------------------------------------- filtres
def test_filters(monkeypatch):
    svc = JobSearchService(providers={})
    now = datetime.now(timezone.utc)
    paris = offer("Dev Python", city="Paris", contract_type="CDI", published_at=now)
    old = offer("Dev Python", city="Lyon", contract_type="CDI", published_at=now - timedelta(days=60))
    remote = JobOfferData(source="t", title="Python dev", company="X", location="Worldwide", remote=True,
                          description="Python", contract_type="CDI")
    java = offer("Dev Java", description="Java Spring", city="Lyon", contract_type="Stage")
    c = SearchCriteria(keywords=["python"], countries=["France"], contract_types=["CDI"], max_age_days=30)
    assert svc.matches(paris, c) and not svc.matches(old, c) and not svc.matches(java, c)
    assert svc.matches(remote, c)  # télétravail « monde entier » accepté pour la France
    assert svc.matches(remote, SearchCriteria(cities=["Lyon"]))  # télétravail accepté hors « remote_only »
    assert not svc.matches(paris, SearchCriteria(remote_only=True))
    assert svc.matches(java, SearchCriteria(technologies=["Spring Boot", "Java"]))
    assert not svc.matches(paris, SearchCriteria(companies=["Globex"]))


def test_deduplication_exact_and_fuzzy():
    a = offer("Data Scientist (H/F)", description="Analyse de données clients avec Python " * 5)
    b = offer("Data Scientist (H/F)", description="Analyse de données clients avec Python " * 6)  # même empreinte
    c = offer("Data Scientist H/F - CDI", city="Lyon 3e", description="Analyse de données clients avec Python " * 5)
    d = offer("Data Engineer", description="Pipelines Spark")
    unique, removed = JobSearchService.deduplicate([a, b, c, d])
    assert removed == 2 and len(unique) == 2


def test_failing_source_does_not_block_search():
    class Broken(JobProvider):
        name = "broken"

        def search(self, criteria):
            raise ExternalServiceError("API en panne")

    class Ok(JobProvider):
        name = "ok"

        def search(self, criteria):
            return [offer("Ingénieur Python")]

    result = JobSearchService(providers={"broken": Broken(), "ok": Ok()}).search(SearchCriteria())
    assert result["stats"]["broken"]["error"] == "API en panne"
    assert len(result["offers"]) == 1 and result["offers"][0]["analysis"]


def test_demo_source(demo_offers):
    assert len(demo_offers) == 9  # 10 offres dont 1 doublon
    assert all(o["source"] == "demo" for o in demo_offers)


# ------------------------------------------------------------- connecteurs
def test_remotive_parsing():
    s = FakeSession([{"jobs": [{"id": 1, "url": "https://r/1", "title": "ML Engineer", "company_name": "Acme",
                                "job_type": "full_time", "publication_date": "2026-11-01T10:00:00",
                                "candidate_required_location": "Europe", "description": "<p>PyTorch</p>",
                                "tags": ["python"]}]}])
    res = RemotiveProvider(session=s).search(SearchCriteria(keywords=["ml"]))
    assert res[0].remote and res[0].contract_type == "CDI" and res[0].description == "PyTorch"
    assert s.calls[0][1]["params"]["search"] == "ml"


def test_arbeitnow_and_themuse_parsing():
    arb = FakeSession([{"data": [{"slug": "s", "title": "Werkstudent Data", "company_name": "B", "location":
                                  "Berlin, Germany", "remote": False, "url": "u", "description": "SQL",
                                  "job_types": ["working student"], "created_at": 1763000000}]}, {"data": []}])
    o = ArbeitnowProvider(session=arb).search(SearchCriteria())[0]
    assert o.city == "Berlin" and o.country == "Germany" and o.contract_type == "Stage"
    muse = FakeSession([{"page_count": 1, "results": [{"id": 9, "name": "Data Analyst", "contents": "<b>SQL</b>",
                                                       "company": {"name": "M"}, "locations": [{"name": "Paris, France"}],
                                                       "levels": [{"name": "Internship"}],
                                                       "refs": {"landing_page": "https://m/9"}}]}])
    m = TheMuseProvider(session=muse).search(SearchCriteria(keywords=["data"]))[0]
    assert m.city == "Paris" and m.country == "France" and m.contract_type == "Stage"


def test_authenticated_providers_require_keys(monkeypatch):
    with pytest.raises(ConfigurationError):
        AdzunaProvider(session=FakeSession([])).search(SearchCriteria())
    with pytest.raises(ConfigurationError):
        FranceTravailProvider(session=FakeSession([])).search(SearchCriteria())


def test_adzuna_and_france_travail_parsing(monkeypatch):
    adz = AdzunaProvider(session=FakeSession([{"results": [{
        "id": "7", "title": "<strong>Data</strong> Scientist", "description": "Python", "company": {"display_name": "Z"},
        "location": {"display_name": "Lyon, Rhône", "area": ["France", "Auvergne-Rhône-Alpes", "Lyon"]},
        "contract_type": "permanent", "redirect_url": "https://a/7", "created": "2026-11-10T00:00:00Z",
        "salary_min": 40000, "salary_max": 50000}]}]))
    monkeypatch.setattr(adz.settings, "adzuna_app_id", "id", raising=False)
    monkeypatch.setattr(adz.settings, "adzuna_app_key", "key", raising=False)
    a = adz.search(SearchCriteria(keywords=["data"], countries=["France"]))[0]
    assert a.title == "Data Scientist" and a.city == "Lyon" and a.contract_type == "CDI" and "40000" in a.salary

    ft = FranceTravailProvider(session=FakeSession([
        {"access_token": "tok", "expires_in": 1500},
        {"resultats": [{"id": "123ABC", "intitule": "Développeur Python (H/F)", "description": "API REST",
                        "dateCreation": "2026-11-15T08:00:00.000Z", "lieuTravail": {"libelle": "69 - LYON 03"},
                        "entreprise": {"nom": "Ent"}, "typeContrat": "CDI", "typeContratLibelle": "Contrat à durée indéterminée",
                        "competences": [{"libelle": "Python"}], "experienceLibelle": "2 ans"}]}]))
    monkeypatch.setattr(ft.settings, "france_travail_client_id", "cid", raising=False)
    monkeypatch.setattr(ft.settings, "france_travail_client_secret", "sec", raising=False)
    FranceTravailProvider._token = None
    f = ft.search(SearchCriteria(keywords=["python"], contract_types=["CDI"]))[0]
    assert f.city == "Lyon 03" and f.country == "France" and "Compétences" in f.description
    assert f.url.endswith("123ABC")


def test_web_page_json_ld_and_heuristic():
    html = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@graph":[
      {"@type":"Organization","name":"Site"},
      {"@type":"JobPosting","title":"Ingénieur NLP","description":"<p>spaCy et Python</p>",
       "hiringOrganization":{"name":"Lexia"},"employmentType":["FULL_TIME"],"datePosted":"2026-11-01",
       "jobLocation":{"address":{"addressLocality":"Lyon","addressCountry":"FR"}}}]}</script></head></html>"""
    o = parse_job_page(html, "https://x/1")
    assert (o.title, o.company, o.city, o.contract_type) == ("Ingénieur NLP", "Lexia", "Lyon", "CDI")
    h = parse_job_page("<html><body><main><h1>Data Analyst</h1><p>SQL et Power BI</p></main></body></html>", "u")
    assert h.title == "Data Analyst" and "Power BI" in h.description


def test_pfe_filter_requires_end_of_studies_and_covers_manual_offers():
    class Board:
        def search(self, criteria):
            return [
                offer("Stage Data - P.F.E."),
                offer("Stage Python", contract_type="Stage", description="Un stage de fin d’études de 6 mois."),
                offer("Data Science Internship", contract_type="Stage"),
                offer("Data Engineer CDI", contract_type="CDI", description="Un stage PFE constitue un plus."),
                offer("Stage QA", contract_type="Stage", description="Ce n’est pas un stage de fin d’études."),
                offer("Junior Data Analyst"),
                offer("Ingénieur IA", contract_type="Stage PFE"),
            ]

    service = JobSearchService(providers={"board": Board()})
    manual = {"title": "Développeur CDI", "url": "https://example.com/cdi",
              "description": "Une expérience en stage PFE constitue un plus."}
    pfe = service.search(SearchCriteria(contract_types=["Stage PFE"]), manual_offer=manual)
    assert {o["title"] for o in pfe["offers"]} == {"Stage Data - P.F.E.", "Stage Python", "Ingénieur IA"}
    assert all(o["contract_type"] == "Stage PFE" for o in pfe["offers"])
    assert pfe["stats"]["manual"]["kept"] == 0

    internships = service.search(SearchCriteria(contract_types=["Stage"]))
    assert {o["title"] for o in internships["offers"]} == {
        "Stage Data - P.F.E.", "Stage Python", "Data Science Internship", "Stage QA", "Ingénieur IA",
    }


def test_indexed_search_reconciles_with_official_offer(monkeypatch):
    from smartjob_ai.jobs.providers.web_search import IndexedDomainProvider

    board = IndexedDomainProvider("linkedin", "linkedin.com")
    monkeypatch.setattr(board.settings, "brave_search_api_key", "test-token")
    monkeypatch.setattr(board.settings, "web_career_hosts", "orange.jobs")
    queries = []

    def fake_index(url, *, params, headers, timeout):
        queries.append(params["q"])
        return {"web": {"results": [{
            "url": "https://www.linkedin.com/jobs/view/1",
            "title": "Ingénieur Python confirmé - Entreprise Exemple | LinkedIn",
        }]}}

    monkeypatch.setattr(board, "_get_json", fake_index)
    monkeypatch.setattr(board, "_read_official", lambda url: pytest.fail("Le site indexé ne doit pas être visité."))

    class Official:
        def search(self, criteria):
            return [JobOfferData(source="greenhouse", title="Ingénieur Python confirmé",
                                 company="Entreprise Exemple", location="Casablanca",
                                 url="https://job-boards.greenhouse.io/exemple/jobs/1")]

    result = JobSearchService(providers={"linkedin": board, "greenhouse": Official()}).search(
        SearchCriteria(keywords=["Python"]))
    assert len(queries) == 3
    assert result["stats"]["linkedin"]["indexed"] == 1
    assert result["stats"]["linkedin"]["official_matches"] == 1
    assert result["offers"][0]["raw"]["discovered_via"] == ["linkedin"]
    assert result["offers"][0]["analysis"]["geographic_fit"] == "maroc"


def test_partial_query_failure_keeps_successful_offers():
    class Provider:
        def search(self, criteria):
            if criteria.keywords == ["SQL"]:
                raise ExternalServiceError("Une requête a échoué")
            return [offer("Développeur Python")]

    criteria = SearchCriteria(keywords=["SQL", "Python"])
    report = JobSearchService(providers={"remotive": Provider()}).search(criteria)
    assert len(report["offers"]) == 1
    assert report["stats"]["remotive"]["failed_queries"] == 1
    assert report["stats"]["remotive"]["error"] is None


def test_smartrecruiters_morocco_paginates_and_reads_official_description(monkeypatch):
    from smartjob_ai.jobs.providers.career_boards import SmartRecruitersProvider

    row = {"id": "9", "name": "Stage Data Analyst", "location": {"city": "Casablanca", "country": "ma"}}
    detail = {"jobAd": {"sections": {
        "jobDescription": {"text": "<p>Analyse de données SQL</p>"},
        "qualifications": {"text": "<p>Stage de fin d'études</p>"},
    }}}
    session = FakeSession([{"content": [{"id": "8", "location": {"country": "fr"}}], "totalFound": 2},
                           {"content": [row], "totalFound": 2}, detail])
    provider = SmartRecruitersProvider(session=session)
    monkeypatch.setattr(provider.settings, "smartrecruiters_boards", "Example=Example")
    monkeypatch.setattr(provider, "PAGE_SIZE", 1)
    results = JobSearchService(providers={provider.name: provider}).search(
        SearchCriteria(keywords=["SQL"], contract_types=["Stage PFE"])
    )
    assert results["stats"][provider.name]["boards_searched"] == 1
    assert [call[1]["params"]["offset"] for call in session.calls[:2]] == [0, 1]
    assert all(call[1]["params"]["country"] == "ma" for call in session.calls[:2])
    result, = results["offers"]
    assert result["contract_type"] == "Stage PFE"
    assert result["analysis"]["geographic_fit"] == "maroc"
    assert result["url"] == "https://jobs.smartrecruiters.com/Example/9"


def test_index_search_paginates_after_trying_alternate_terms(monkeypatch):
    from smartjob_ai.jobs.providers.web_search import IndexedDomainProvider

    row = {"title": "Stage BI", "url": "https://ma.example.org/stage"}
    session = FakeSession([
        {"query": {"more_results_available": True}, "web": {"results": [row]}},
        {"web": {"results": []}},
        {"web": {"results": []}},
        {"web": {"results": []}},
        {"web": {"results": []}},
        {"web": {"results": [row]}},
    ])
    provider = IndexedDomainProvider("example", "ma.example.org")
    provider.session = session
    monkeypatch.setattr(provider.settings, "brave_search_api_key", "test-key")
    monkeypatch.setattr(provider.settings, "web_career_hosts", "")
    assert provider.search(SearchCriteria(keywords=["BI", "Python"], contract_types=["Stage PFE"])) == []
    assert [call[1]["params"]["offset"] for call in session.calls] == [0, 0, 0, 0, 0, 1]
    assert "Python stage PFE" in session.calls[1][1]["params"]["q"]
    assert "BI final year internship" in session.calls[2][1]["params"]["q"]
    assert provider.report["indexed"] == 1
    assert provider.report["pages_searched"] == 6


def test_short_search_terms_match_whole_words():
    service = JobSearchService(providers={})
    criteria = SearchCriteria(keywords=["BI"])
    assert not service.matches(offer("Stage comptabilité"), criteria)
    assert service.matches(offer("Stage Power BI"), criteria)


def test_tavily_and_brave_discovery_are_independent(monkeypatch):
    from smartjob_ai.jobs.providers import web_search

    service = JobSearchService()
    monkeypatch.setattr(service.settings, "tavily_api_key", "example-key")
    monkeypatch.setattr(service.settings, "brave_search_api_key", "example-brave")
    monkeypatch.setattr(service.settings, "web_career_hosts", "orange.jobs")
    criteria = SearchCriteria(sources=["web_search"], keywords=["SQL"], contract_types=["Stage PFE"])
    providers = service._resolve(criteria)
    assert {"tavily", "linkedin"} <= set(providers)
    assert set(service._resolve(SearchCriteria(sources=["demo"]))) == {"demo"}

    class Response:
        status_code = 200

        def json(self):
            return {"results": [
                {"url": "https://orange.jobs/stage", "title": "Stage SQL"},
                {"url": "https://www.linkedin.com/jobs/view/1", "title": "Stage SQL"},
                {"url": "https://orange.jobs.example.org/stage", "title": "Stage SQL"},
            ]}

    calls = []
    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr(web_search.requests, "post", fake_post)
    tavily = providers["tavily"]
    pages = []
    def read(url):
        pages.append(url)
        return JobOfferData(source="tavily", title="Stage PFE SQL", company="Orange",
                            location="Rabat", url=url, raw={"extraction": "json-ld"})

    monkeypatch.setattr(tavily, "_read_official", read)
    brave = providers["linkedin"]
    def unavailable(*args):
        raise ExternalServiceError("Brave indisponible")

    monkeypatch.setattr(brave, "_index", unavailable)
    result = JobSearchService(providers={"linkedin": brave, "tavily": tavily}).search(criteria)
    assert result["stats"]["linkedin"]["error"]
    assert result["stats"]["tavily"]["engine"] == "Tavily"
    assert result["stats"]["tavily"]["indexed"] == 2
    assert result["stats"]["tavily"]["verified_pages"] == 1
    assert len(result["offers"]) == 1
    assert pages == ["https://orange.jobs/stage"]
    assert len(calls) == 3
    assert all(kwargs["headers"]["Authorization"] == "Bearer example-key" and
               "orange.jobs" in kwargs["json"]["include_domains"] for _, kwargs in calls)


def test_jooble_maroc_restricts_pfe_and_redacts_key(monkeypatch):
    from smartjob_ai.jobs.providers.job_boards import JoobleProvider

    session = FakeSession([{"jobs": [
        {"id": 5, "title": "Stage PFE SQL", "location": "Rabat", "type": "Full-time",
         "snippet": "<b>SQL</b>", "link": "https://ma.jooble.org/jdp/5"},
        {"id": 6, "title": "Stage SQL", "location": "Rabat", "snippet": "SQL"},
    ]}])
    provider = JoobleProvider(session)
    monkeypatch.setattr(provider.settings, "jooble_api_key", "test-secret")
    criteria = SearchCriteria(keywords=["SQL"], contract_types=["Stage PFE"])
    result = JobSearchService(providers={provider.name: provider}).search(criteria)
    kept, = result["offers"]
    assert kept["title"] == "Stage PFE SQL"
    assert kept["description"] == "SQL"
    assert kept["analysis"]["geographic_fit"] == "maroc"
    assert session.calls[0][1]["json"]["location"] == "Maroc"
    assert [call[1]["json"]["page"] for call in session.calls] == [1, 2]
    real_sources = JobSearchService()
    assert "jooble" in real_sources._resolve(SearchCriteria())
    assert set(real_sources._resolve(SearchCriteria(sources=["demo"]))) == {"demo"}

    def transport_error(url, **kwargs):
        import requests
        raise requests.ConnectionError(url)

    monkeypatch.setattr(session, "post", transport_error)
    result = JobSearchService(providers={provider.name: provider}).search(criteria)
    assert result["stats"]["jooble"]["error"]
    assert "test-secret" not in str(result)


def test_himalayas_uses_morocco_filter_and_keeps_application_link(monkeypatch):
    from smartjob_ai.jobs.providers.job_boards import HimalayasProvider

    row = {"title": "SQL Internship", "description": "<p>SQL et Python</p>",
           "companyName": "Example", "employmentType": "Intern",
           "guid": "https://himalayas.app/companies/example/jobs/sql",
           "applicationLink": "https://example.com/apply"}
    session = FakeSession([{"jobs": [row, {**row, "title": "SQL Stage clos", "expiryDate": 100}]}, {}])
    provider = HimalayasProvider(session)
    monkeypatch.setattr(provider.settings, "himalayas_api_key", "")
    criteria = SearchCriteria(keywords=["SQL"], contract_types=["Stage"])
    result = JobSearchService(providers={provider.name: provider}).search(criteria)
    kept, = result["offers"]
    assert kept["analysis"]["geographic_fit"] == "remote_maroc"
    assert kept["url"] == row["guid"]
    assert kept["raw"]["apply_url"] == row["applicationLink"]
    assert session.calls[0][1]["params"] == {
        "country": "MA", "page": 1, "q": "SQL", "employment_type": "Intern",
    }
    assert session.calls[0][1]["headers"] == {}


def test_target_advances_before_slow_source(monkeypatch):
    from threading import Event
    from smartjob_ai.jobs.models import JobOfferData, SearchCriteria
    from smartjob_ai.jobs.search_service import JobSearchService

    started, release = Event(), Event()

    class Slow:
        def search(self, criteria):
            started.set()
            assert release.wait(4)
            return []

    class Fast:
        def search(self, criteria):
            assert started.wait(2)
            return [JobOfferData(source="fast", title="Python", company=name, description="Python")
                    for name in ("A", "A", "B", "C")]

    service = JobSearchService({"slow": Slow(), "fast": Fast()})
    monkeypatch.setattr(service.settings, "search_target", 2)
    try:
        result = service.search(SearchCriteria())
        assert len(result["offers"]) == 2
        assert result["duplicates_removed"] == 1
        assert result["stats"]["slow"]["stopped_at_target"]
    finally:
        release.set()
