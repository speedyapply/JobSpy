import json
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from requests import Response

from jobspy import scrape_jobs
from jobspy.model import ScraperInput, Site


def card(slug, **fields):
    return {
        "slug": slug,
        "url": f"https://ceruleanjobs.com/jobs/{slug}/",
        "title": "Watchmaker",
        "brand": {
            "name": "Example house",
            "url": "https://ceruleanjobs.com/careers/example/",
        },
        "city": "Geneva",
        "region": "",
        "country": "Switzerland",
        "employmentType": "full-time",
        "seniorityLevel": "senior",
        "department": "manufacturing-artisanal",
        "industry": "watches-horology",
        "description": "Work with steel & gold.",
        **fields,
    }


def response(data=None, status=200):
    result = Response()
    result.status_code = status
    result._content = json.dumps(data).encode()
    return result


def page(rows, offset=0, more=False, warnings=()):
    return response(
        {"results": rows, "hasMore": more, "offset": offset, "warnings": warnings}
    )


class CeruleanTests(TestCase):
    def setUp(self):
        mocked = patch("jobspy.cerulean.RequestsRotating.get")
        self.get = mocked.start()
        self.addCleanup(mocked.stop)

    def search(self, **kwargs):
        return scrape_jobs(site_name="cerulean", verbose=0, **kwargs)

    def test_registration_is_opt_in(self):
        self.assertNotIn(Site.CERULEAN, ScraperInput().site_name)

    def test_filters_pagination_and_canonical_records(self):
        self.get.side_effect = [
            page(
                [card("a", url="https://ceruleanjobs.com/jobs/original-link/")],
                offset=5,
                more=True,
            ),
            page([card("a"), card("b")], offset=6),
        ]
        jobs = self.search(
            search_term="watchmaker",
            location="Geneva",
            job_type="fulltime",
            offset=5,
            results_wanted=3,
        )
        self.assertEqual(
            self.get.call_args_list[0].args, ("https://ceruleanjobs.com/api/search",)
        )
        self.assertEqual(
            self.get.call_args_list[0].kwargs["params"],
            {
                "query": "watchmaker",
                "location": "Geneva",
                "employment-type": "full-time",
                "limit": 3,
                "offset": 5,
            },
        )
        self.assertEqual(self.get.call_args_list[1].kwargs["params"]["offset"], 6)
        self.assertEqual(list(jobs.id), ["cerulean-a", "cerulean-b"])
        job = jobs.iloc[0]
        self.assertEqual(job.site, "cerulean")
        self.assertEqual(job.job_url, "https://ceruleanjobs.com/jobs/original-link/")
        self.assertEqual(job.location, "Geneva, Switzerland")
        self.assertEqual(job.job_type, "fulltime")
        self.assertTrue(jobs.is_remote.isna().all())
        self.assertTrue(jobs.job_url_direct.isna().all())

    def test_page_size_and_result_limit(self):
        self.get.side_effect = [
            page([card(str(i)) for i in range(48)], more=True),
            page([card("48")], offset=48),
        ]
        jobs = self.search(results_wanted=49)
        self.assertEqual(len(jobs), 49)
        self.assertEqual(
            [call.kwargs["params"]["limit"] for call in self.get.call_args_list],
            [48, 1],
        )

    def test_age_filter_checks_all_ranked_pages_and_unstamped_listings(self):
        now = datetime.now(timezone.utc)
        self.get.side_effect = [
            page(
                [
                    card("stale", datePosted=(now - timedelta(days=5)).isoformat()),
                    card("no-date"),
                ],
                more=True,
            ),
            page([card("recent", datePosted=now.isoformat())], offset=2),
        ]
        jobs = self.search(search_term="watchmaker", hours_old=24, results_wanted=1)
        self.assertEqual(jobs.iloc[0].id, "cerulean-recent")
        self.assertEqual(jobs.iloc[0].date_posted, now.date())

    def test_age_cutoff_is_inclusive_even_at_zero(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.get.return_value = page([card("now", datePosted=now.isoformat())])
        with patch("jobspy.cerulean.datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            jobs = self.search(hours_old=0)
        self.assertEqual(list(jobs.id), ["cerulean-now"])

    def test_stale_index_stops_an_age_limited_search(self):
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.get.return_value = response(
            {
                "results": [card("old", datePosted=old)],
                "offset": 0,
                "hasMore": True,
                "indexBuiltAt": old,
            }
        )
        jobs = self.search(hours_old=1)
        self.assertTrue(jobs.empty)
        self.assertFalse(jobs.attrs["errors"])
        self.get.assert_called_once()

    def test_detail_salary_and_description_are_typed_and_escaped(self):
        self.get.side_effect = [
            page([card("gold")]),
            response(
                {
                    "status": "open",
                    "description": "Inspect pieces < 5 mm & sign off.",
                    "qualifications": ["Read <drawings>"],
                    "benefits": "Workshop training.",
                    "compensation": {"min": 24, "currency": "CAD", "period": "hourly"},
                    "skills": ["Polishing"],
                    "employerOverview": "An independent workshop.",
                }
            ),
        ]
        jobs = self.search(
            fetch_description=True,
            enforce_annual_salary=True,
            description_format="html",
        )
        self.assertEqual(
            self.get.call_args_list[1].args, ("https://ceruleanjobs.com/api/jobs/gold",)
        )
        job = jobs.iloc[0]
        self.assertEqual(job.interval, "yearly")
        self.assertEqual(job.min_amount, 24 * 2080)
        self.assertTrue(jobs.max_amount.isna().all())
        self.assertEqual(job.currency, "CAD")
        self.assertEqual(job.skills, "Polishing")
        self.assertEqual(job.company_description, "An independent workshop.")
        self.assertIn("Inspect pieces &lt; 5 mm &amp; sign off.", job.description)
        self.assertIn("Read &lt;drawings&gt;", job.description)

    def test_removed_listings_and_partial_detail_failure(self):
        self.get.side_effect = [
            page([card("closed"), card("gone"), card("unavailable")]),
            response({"status": "closed"}),
            response(status=404),
            response(status=503),
        ]
        jobs = self.search(fetch_description=True, description_format="plain")
        self.assertEqual(list(jobs.id), ["cerulean-unavailable"])
        self.assertEqual(jobs.iloc[0].description, "Work with steel & gold.")
        self.assertIn("503", jobs.attrs["warnings"]["cerulean"][0])
        self.assertFalse(jobs.attrs["errors"])

    def test_warnings_and_failed_search_preserve_previous_results(self):
        self.get.side_effect = [
            page(
                [card("first")],
                more=True,
                warnings=[{"message": "Unknown location.", "suggestions": ["Geneva"]}],
            ),
            response(status=503),
        ]
        with self.assertLogs("jobspy.cerulean", level="ERROR"):
            jobs = self.search()
        self.assertEqual(list(jobs.id), ["cerulean-first"])
        self.assertIn("Geneva", jobs.attrs["warnings"]["cerulean"][0])
        self.assertIn("503", jobs.attrs["errors"]["cerulean"])

    def test_offset_cap_remote_and_easy_apply(self):
        for args in ({"offset": 10001}, {"is_remote": True}, {"easy_apply": True}):
            with self.subTest(args=args):
                jobs = self.search(**args)
                self.assertTrue(jobs.empty)
                self.assertTrue(jobs.attrs["warnings"]["cerulean"])
        self.get.assert_not_called()
