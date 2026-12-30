import json
import unittest
from unittest.mock import Mock, patch

from jobspy import scrape_jobs
from jobspy.model import ScraperInput, Site


def posting(n):
    return dict(
        id=n,
        title="Engineer",
        organization="Example",
        url=f"https://example.org/{n}",
        description_text="Use <code> & test",
        salary=dict(min=30, max=35, currency="USD", period="HOUR", source="employer"),
        locations=[
            dict(label="Seattle, WA", state="WA"),
            dict(label="Denver, CO", state="CO"),
        ],
        employment_types=["CONTRACTOR"],
        remote=True,
    )


def page(jobs, cursor=None):
    return Mock(
        status_code=200,
        content=json.dumps(dict(jobs=jobs, next_cursor=cursor)).encode(),
    )


@patch("jobspy.thejobsapi.RequestsRotating.get")
class JobsFeedTest(unittest.TestCase):
    def test_page_after_filters(self, get):
        self.assertNotIn(Site.THEJOBSAPI, ScraperInput().site_name)
        get.side_effect = [
            page([dict(posting(1), title="Designer"), posting(2)], "abc"),
            page([posting(2), posting(3)], "more"),
        ]
        jobs = scrape_jobs(
            site_name="thejobsapi",
            search_term="engineer example",
            location="CO",
            offset=1,
            results_wanted=1,
            job_type="contract",
            is_remote=True,
            description_format="html",
        )
        self.assertEqual(jobs.id.tolist(), ["tja-3"])
        self.assertEqual(jobs.interval.tolist(), ["hourly"])
        self.assertEqual(jobs.min_amount.tolist(), [30])
        self.assertEqual(jobs.location.tolist(), ["Seattle, WA; Denver, CO"])
        self.assertIn("&lt;code&gt;", jobs.description.iloc[0])
        self.assertEqual(
            [call.kwargs["params"] for call in get.call_args_list],
            [{"limit": "100"}, {"limit": "100", "cursor": "abc"}],
        )

    def test_missing_fields(self, get):
        get.return_value = page(
            [
                dict(
                    id=5,
                    title="Manager",
                    organization="Example",
                    url="https://example.org/5",
                )
            ]
        )
        jobs = scrape_jobs(site_name="thejobsapi")
        self.assertTrue(jobs.min_amount.isna().all())
        self.assertTrue(jobs.date_posted.isna().all())
        self.assertTrue(scrape_jobs(site_name="thejobsapi", hours_old=24).empty)
        self.assertTrue(scrape_jobs(site_name="thejobsapi", location="CA").empty)

    def test_repeated_cursor(self, get):
        get.return_value = page([posting(1)], "abc")
        jobs = scrape_jobs(site_name="thejobsapi")
        self.assertEqual(jobs.id.tolist(), ["tja-1"])
        self.assertIn("thejobsapi", jobs.attrs["errors"])
        self.assertEqual(get.call_count, 2)
