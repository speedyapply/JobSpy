import json
import unittest
from unittest.mock import Mock, patch

from jobspy import scrape_jobs
from jobspy.model import ScraperInput, Site

NEXT = "/api/v1/jobs?page=2&snapshot=abc"


def page(*titles, following=None):
    cards = [
        dict(
            title=title,
            company="Example",
            id=title,
            url=f"https://freshremoteroles.com/jobs/{title}?utm_source=api",
            location="Worldwide",
            published_at="2026-12-01T00:00:00Z",
            technologies=[{"code": "python", "label": "Python"}],
            employment_type={"code": "FULL_TIME", "label": "Full-time"},
        )
        for title in titles
    ]
    return Mock(
        status_code=200, content=json.dumps({"jobs": cards, "next": following}).encode()
    )


class FreshRemoteRolesTest(unittest.TestCase):
    @patch("jobspy.freshremoteroles.time.sleep")
    @patch("requests.Session.get")
    def test_matching_before_paging(self, get, sleep):
        self.assertNotIn(Site.FRESHREMOTEROLES, ScraperInput().site_name)
        get.side_effect = [
            page("Design", "Engineer1", following=NEXT),
            page("Engineer2", "Engineer3", following=NEXT),
        ]
        jobs = scrape_jobs(
            site_name="freshremoteroles",
            search_term="PYTHON engineer",
            location="de",
            offset=1,
            results_wanted=1,
        )
        self.assertEqual(jobs.title.tolist(), ["Engineer2"])
        self.assertTrue(jobs.is_remote.iloc[0])
        self.assertTrue(jobs.job_url.iloc[0].endswith("Engineer2?utm_source=api"))
        self.assertEqual(
            [call.args[0] for call in get.call_args_list],
            [
                "https://freshremoteroles.com/api/v1/jobs?country=DE",
                "https://freshremoteroles.com" + NEXT,
            ],
        )
        sleep.assert_called_once()

    @patch("requests.Session.get")
    def test_stop_on_failure(self, get):
        for response in [
            Mock(status_code=429),
            page("Engineer", following="https://example.org/"),
        ]:
            get.reset_mock()
            get.return_value = response
            jobs = scrape_jobs(site_name="freshremoteroles", search_term="designer")
            self.assertTrue(jobs.empty)
            self.assertIn("freshremoteroles", jobs.attrs["errors"])
            get.assert_called_once()
