import unittest
from unittest.mock import Mock, patch

from jobspy import scrape_jobs

CARD = """<div class="base-search-card" data-entity-urn="urn:li:jobPosting:42">
<h3 class="base-search-card__title">Engineer</h3>
<h4 class="base-search-card__subtitle">Example</h4>
<span class="job-search-card__location">Denver, CO</span></div>"""
APPLY = '<button class="apply-button">Apply</button>'
CLOSED = "<span>No longer accepting applications</span>"
URL = "https://www.linkedin.com/jobs/view/engineer-42/"


class AvailabilityTest(unittest.TestCase):
    def lookup(self, body="", url=URL, code=200, fetch=True):
        with patch("jobspy.linkedin.create_session") as session:
            get = session.return_value.get
            get.side_effect = [
                Mock(status_code=200, text=CARD),
                Mock(status_code=code, text=body, url=url),
            ]
            jobs = scrape_jobs(
                site_name="linkedin", results_wanted=1, fetch_description=fetch
            )
            self.assertEqual(get.call_count, 2 if fetch else 1)
            self.assertEqual(jobs.id.tolist(), ["li-42"])
            return jobs.availability_status.iloc[0], jobs.availability_reason.iloc[0]

    def test_header(self):
        for html, status, reason in [
            (APPLY, "active", "apply_control"),
            (CLOSED, "expired", "explicit_closure_notice"),
            (APPLY + CLOSED, "unknown", "conflicting_signals"),
            (
                '<button class="apply-button" disabled>Apply</button>',
                "unknown",
                "no_signal",
            ),
            ("", "unknown", "no_signal"),
        ]:
            with self.subTest(html=html):
                page = f'<section class="top-card-layout">{html}</section>'
                self.assertEqual(self.lookup(page + APPLY + CLOSED), (status, reason))

    def test_unverified(self):
        header = f'<section class="top-card-layout">{APPLY}</section>'
        self.assertEqual(self.lookup(fetch=False), ("unknown", "not_checked"))
        self.assertEqual(self.lookup(code=429), ("unknown", "detail_error"))
        self.assertEqual(
            self.lookup('<form class="login__form"></form>' + header),
            ("unknown", "access_required"),
        )
        for url in (
            URL.replace("42", "142"),
            URL.replace("linkedin.com", "example.com"),
            "https://www.linkedin.com/jobs/",
        ):
            self.assertEqual(self.lookup(header, url), ("unknown", "redirected"))
