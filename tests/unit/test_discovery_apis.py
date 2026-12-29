import unittest
from unittest.mock import Mock, patch

from smartjob_ai.jobs.models import SearchCriteria
from smartjob_ai.jobs.providers.discovery_apis import ApifyProvider, JSearchProvider
from smartjob_config.exceptions import ConfigurationError, ExternalServiceError


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.criteria = SearchCriteria(keywords=["Python"], cities=["Casablanca"], contract_types=["Stage PFE"])
        self.j = JSearchProvider(session=Mock())
        self.a = ApifyProvider(session=Mock())
        self.j.settings = Mock(rapidapi_key="test")
        self.a.settings = Mock(apify_token="test", apify_actor_id="fantastic-jobs/advanced-linkedin-job-search-api")

    def test_cursor_and_morocco(self):
        row = {"job_title": "Stage Python", "job_apply_link": "https://example.org/1", "job_city": "Casablanca"}
        self.j._get_json = Mock(side_effect=[{"data": {"jobs": [row], "cursor": "next"}},
                                             {"data": {"jobs": [], "cursor": None}}])
        jobs = self.j.search(self.criteria)
        self.assertEqual(jobs[0].city, "Casablanca")
        params = self.j._get_json.call_args.kwargs["params"]
        self.assertEqual(params["country"], "ma")
        self.assertEqual(params["cursor"], "next")
        self.assertIn("Stage PFE", params["query"])

    def test_missing_keys(self):
        self.j.settings.rapidapi_key = ""
        self.a.settings.apify_token = ""
        for p in (self.a, self.j):
            with self.assertRaises(ConfigurationError):
                p.search(self.criteria)

    @patch("smartjob_ai.jobs.providers.discovery_apis.requests.post")
    def test_apify_dataset(self, post):
        post.return_value.status_code = 201
        post.return_value.json.return_value = [{"title": "Stage PFE", "url": "https://example.org/2",
                                                "locations_derived": ["Casablanca, Morocco"], "description_text": "Python"}]
        jobs = self.a.search(self.criteria)
        self.assertIn("Morocco", jobs[0].location)
        self.assertEqual(jobs[0].description, "Python")
        self.assertEqual(post.call_args.kwargs["json"]["locationSearch"], ["Casablanca"])

    @patch("smartjob_ai.jobs.providers.discovery_apis.requests.post")
    def test_quota_no_second_run(self, post):
        post.return_value.status_code = 429
        with self.assertRaises(ExternalServiceError):
            self.a.search(self.criteria)
        post.assert_called_once()

    def test_partial_page_failure(self):
        self.j._get_json = Mock(side_effect=[{"data": {"jobs": [{"job_title": "Stage", "job_apply_link": "https://example.org/job"}],
                                                       "cursor": "next"}}, ExternalServiceError("quota")])
        self.assertEqual(len(self.j.search(self.criteria)), 1)
        self.assertEqual(self.j.report["failed_queries"], 1)
