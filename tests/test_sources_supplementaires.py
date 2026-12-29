import json
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

import requests

from smartjob_ai.jobs.models import SearchCriteria
from smartjob_ai.jobs.providers import PROVIDERS
from smartjob_ai.jobs.providers.additional_sources import InriaProvider, JobicyProvider, PoleDigitalProvider
from smartjob_ai.jobs.search_service import JobSearchService
from smartjob_config.exceptions import ExternalServiceError

POLE_LINK = "https://poledigital.ma/appel-a-candidatures-projets-de-fin-detudes-2027/"
LISTING = f'<a href="{POLE_LINK}">Postuler</a>'
POLE = """<article><p>Modalités à Rabat. Date limite : 20 décembre 2026 23h59</p>
<ol><li>Développement de fonctionnalités pour une plateforme de chatbots agricoles → <a href="https://forms.gle/Rag001">forms.gle/Rag001</a></li>
<li>Amélioration de la plateforme de veille AgriTech et classification Python → <a href="https://forms.gle/Agri002">Formulaire</a></li>
<li>Texte d’une candidature étrangère non publiée → <a href="https://evil.example/path">Formulaire</a></li></ol>
</article>"""
INRIA = """<ul><li><h2><a href="/public/classic/fr/offres/2026-10556">Stage M2 – Optimisation combinatoire</a></h2>
<ul><li>Référence de l'offre: 2026-10556</li><li>Ville : Lille</li><li>Équipe Inria : BONUS</li>
<li>Date limite pour postuler : 2026-12-31</li></ul></li>
<li><h2><a href="/public/classic/fr/offres/2026-10557">Stage – Statistiques</a></h2>
<ul><li>Référence : 2026-10557</li><li>Date limite pour postuler : 2026-11-30</li></ul></li></ul>"""


class Session:
    def __init__(self, entries):
        self.entries = entries
        self.urls = []
    def get(self, url, **kwargs):
        self.urls.append(url)
        content, kind, status = self.entries[url]
        r = requests.Response()
        r.status_code = status
        r.headers["Content-Type"] = kind
        r.encoding = "utf-8"
        r._content = content.encode() if isinstance(content, str) else json.dumps(content).encode()
        return r


def html(body):
    return (body, "text/html", 200)


ROBOTS = ("User-agent: *\nDisallow: /admin/","text/plain",200)


class SourceTests(unittest.TestCase):
    def test_pole_active_distinct_offers_and_no_form_open(self):
        session = Session({"https://poledigital.ma/robots.txt": ROBOTS,
                           PoleDigitalProvider.BOARD: html(LISTING), POLE_LINK: html(POLE)})
        source = PoleDigitalProvider(session)
        with patch("smartjob_ai.jobs.providers.additional_sources._today", return_value=date(2026, 12, 11)):
            offers = source.search(SearchCriteria(contract_types=["Stage PFE"]))
        self.assertEqual(len(offers), 2)
        self.assertEqual(len(JobSearchService.deduplicate(offers)[0]), 2)
        self.assertTrue(all(x.country == "Maroc" and x.city == "Rabat" for x in offers))
        self.assertEqual(session.urls, ["https://poledigital.ma/robots.txt", source.BOARD, POLE_LINK])
        with patch("smartjob_ai.jobs.providers.additional_sources._today", return_value=date(2026, 12, 21)):
            self.assertEqual(source.search(SearchCriteria()), [])

    def test_inria_filters_closed_and_keeps_official_url(self):
        source = InriaProvider(Session({"https://jobs.inria.fr/robots.txt": ROBOTS, InriaProvider.BOARD: html(INRIA)}))
        with patch("smartjob_ai.jobs.providers.additional_sources._today", return_value=date(2026, 12, 11)):
            offers = source.search(SearchCriteria(contract_types=["Stage"]))
        self.assertEqual([(o.external_id, o.country, o.city) for o in offers], [("2026-10556", "France", "Lille")])

    def test_robots_denied(self):
        s = Session({"https://jobs.inria.fr/robots.txt": ("User-agent: *\nDisallow: /","text/plain",200)})
        with self.assertRaises(ExternalServiceError):
            InriaProvider(s).search(SearchCriteria())
        self.assertEqual(len(s.urls), 1)

    def test_jobicy_public_link_and_geo(self):
        good = {"id":1,"url":"https://jobicy.com/jobs/1","jobTitle":"Python Data Engineer",
                "companyName":"Example","jobGeo":"France","jobType":["full-time"],
                "jobExcerpt":"Data pipelines with Python", "pubDate":datetime.now(timezone.utc).isoformat()}
        s = Session({JobicyProvider.URL: ({"jobs":[good,good,{**good,"url":"https://example.org/foo"}]}, "application/json",200)})
        provider = JobicyProvider(s)
        self.assertEqual(provider.search(SearchCriteria(contract_types=["Stage PFE"])), [])
        outcomes = provider.search(SearchCriteria())
        self.assertEqual(len(outcomes), 1)
        self.assertTrue(outcomes[0].remote)
        self.assertEqual(outcomes[0].location,"France")
        self.assertEqual(len(s.urls), 1)

    def test_sources_available_and_filtering(self):
        self.assertTrue({"pole_digital", "inria", "jobicy"} <= PROVIDERS.keys())
        provider = PoleDigitalProvider(Session({"https://poledigital.ma/robots.txt": ROBOTS,
            PoleDigitalProvider.BOARD: html(LISTING), POLE_LINK: html(POLE)}))
        with patch("smartjob_ai.jobs.providers.additional_sources._today", return_value=date(2026, 12, 11)):
            result = JobSearchService({"pole_digital":provider}).search(
                SearchCriteria(real_only=True, keywords=["chatbots"], countries=["Maroc"], contract_types=["Stage PFE"]))
        self.assertEqual(len(result["offers"]), 1)
        self.assertEqual(result["stats"]["pole_digital"]["filtered_out"], 1)
