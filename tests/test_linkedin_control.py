"""Offline LinkedIn worker exercises with real parsing and temporary state."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from requests import Response

from jobspy import SCRAPER_MAPPING
from jobspy.linkedin import LinkedIn
from jobspy.model import Site
from scripts.daily_job_search import collect, worker
from scripts.linkedin_control import retry_seconds

CARD = """<div class="base-search-card" data-entity-urn="urn:job:{id}">
<h3 class="base-search-card__title">AI Scientist</h3>
<h4 class="base-search-card__subtitle">Example</h4>
<span class="job-search-card__location">London</span></div>"""
DETAIL = """<div class="show-more-less-html__markup">Research opportunity</div>
<h3 class="description__job-criteria-subheader">Employment type</h3>
<span class="description__job-criteria-text">Full-time</span>
<span class="compensation__salary">$100,000 - $120,000</span>"""


def response(body="", status=200, retry=None):
    value = Response()
    value.url = "https://www.linkedin.com/jobs/view/1"
    value.status_code = status
    value._content = body.encode()
    if retry:
        value.headers["Retry-After"] = retry
    return value


class ControlTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "runs"
        self.profile = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "tests/fixtures/daily-search-profile.json"
            ).read_text()
        )
        self.profile["searches"][0]["settings"]["site_name"] = ["linkedin"]
        self.profile["linkedin_rate_control"] = {
            "minimum_request_interval_seconds": 5,
            "description_cache_hours": 24,
            "fallback_cooldown_seconds": 300,
            "consecutive_429_limit": 3,
        }
        self.now = 1700000000
        self.send = self.enter_patch("requests.Session.request")
        self.enter_patch(
            "scripts.linkedin_control.time.time", side_effect=lambda: self.now
        )
        self.sleep = self.enter_patch(
            "scripts.linkedin_control.time.sleep", side_effect=self.advance
        )

    def advance(self, seconds):
        self.now += seconds

    def enter_patch(self, name, **kwargs):
        mock = patch(name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def search(self, *responses, run="first"):
        target = self.root / run / "search.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        self.send.side_effect = responses
        before = self.send.call_count
        worker(
            dict(
                self.profile["searches"][0],
                linkedin_rate_control=self.profile["linkedin_rate_control"],
            ),
            target,
        )
        self.assertEqual(self.send.call_count - before, len(responses))
        self.assertIs(SCRAPER_MAPPING[Site.LINKEDIN], LinkedIn)
        return json.loads(target.read_text())

    def test_pacing_cache_and_expiry(self):
        page = response(CARD.format(id=1))
        first = self.search(page, response(DETAIL))
        self.sleep.assert_called_once_with(5)
        cached = self.search(page, run="second")
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(first["jobs"], cached["jobs"])
        self.assertEqual(cached["jobs"][0]["job_type"], "fulltime")
        self.assertEqual(cached["report"]["linkedin_control"]["cache_hits"], 1)
        self.advance(86400)
        self.search(page, response(DETAIL))

    def test_detail_limit_preserves_rows_and_blocks_next_worker(self):
        page = response(CARD.format(id=1) + CARD.format(id=2))
        result = self.search(page, response(status=429, retry="600"))
        self.assertEqual(len(result["jobs"]), 2)
        self.assertIn("429", result["report"]["warnings"]["linkedin"][0])
        self.assertEqual(result["report"]["linkedin_control"]["skipped_details"], 1)
        self.advance(599)
        self.assertIn(
            "cooldown", self.search(run="second")["report"]["errors"]["linkedin"]
        )
        self.advance(1)
        self.search(page, response(DETAIL), response(DETAIL), run="second")

    def test_breaker_and_recovery(self):
        for _ in range(3):
            self.search(response(status=429))
            self.advance(300)
        self.assertIn("suspended", self.search()["report"]["errors"]["linkedin"])
        self.search(response(CARD.format(id=1)), response(DETAIL), run="second")
        self.search(response(status=429), run="second")
        self.advance(300)
        self.search(response(CARD.format(id=1)), run="second")

    def test_retry_date(self):
        self.assertEqual(retry_seconds("Tue, 14 Nov 2023 22:23:20 GMT", self.now), 600)
        self.assertEqual(retry_seconds("invalid", self.now), 0)

    def test_only_linkedin_workers_get_policy_and_timeout(self):
        self.profile.pop("role_searches", None)
        self.profile["linkedin_rate_control"]["search_timeout_seconds"] = 90
        self.profile["searches"] = [
            {"id": str(i), "settings": {"site_name": sites}}
            for i, sites in enumerate(
                ("linkedin", ["linkedin"], ["indeed"], ["linkedin", "indeed"])
            )
        ]
        process = self.enter_patch("scripts.daily_job_search.subprocess.run")
        process.return_value.returncode = 1
        collect(self.profile, self.root)
        self.assertEqual(process.call_count, 4)
        for i, call in enumerate(process.call_args_list):
            spec = json.loads(call.args[0][-2])
            self.assertEqual("linkedin_rate_control" in spec, i < 2)
            self.assertEqual(
                call.kwargs["timeout"],
                90 if i < 2 else self.profile["search_timeout_seconds"],
            )

    def test_invalid_policy_rejected_before_collection(self):
        process = self.enter_patch("scripts.daily_job_search.subprocess.run")
        self.profile["linkedin_rate_control"]["consecutive_429_limit"] = 0
        with self.assertRaisesRegex(ValueError, "consecutive_429_limit"):
            collect(self.profile, self.root)
        process.assert_not_called()
