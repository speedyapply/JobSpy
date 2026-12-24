"""Offline regression tests: uv run python -m unittest discover -s tests -v."""

import json
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import requests
from pydantic import ValidationError

from jobspy import scrape_jobs
from jobspy.jobylon import Jobylon
from jobspy.model import Country, JobType, ScraperInput, Site
from jobspy.util import RequestsRotating

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
URL = "https://emp.jobylon.com/jobs/123-cinia-data-engineer/"


def posting(**overrides):
    data = {
        "@type": "JobPosting",
        "title": "Data Engineer",
        "datePosted": "2026-12-24T11:00:00Z",
        "description": "<p>Build <strong>data</strong> tools.</p>",
        "hiringOrganization": {"name": "Cinia", "sameAs": "https://www.cinia.fi/"},
        "jobLocation": [
            {"address": {"addressLocality": "Stockholm", "addressCountry": "SE"}},
            {
                "address": {
                    "addressLocality": "Tampere",
                    "streetAddress": "Tampere, Suomi",
                }
            },
        ],
    }
    data.update(overrides)
    return data


def html(data):
    return (
        '<script type="application/ld+json">'
        + json.dumps(data)
        + '</script><a href="/applications/jobs/123/create/">Apply</a>'
    )


def response(text, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = text.encode()
    result.url = URL
    return result


class JobylonTests(unittest.TestCase):
    def setUp(self):
        self.scraper = Jobylon()
        self.scraper.delay = 0
        self.scraper.session = RequestsRotating()
        self.search = ScraperInput(
            site_name=[Site.JOBYLON],
            location="Finland",
            hours_old=168,
            jobylon_location_aliases={"Suomi": "Finland", "FI": "Finland"},
        )

    def parse(self, data=None, **settings):
        search = self.search.model_copy(update=settings)
        return self.scraper._parse(
            html(posting() if data is None else data), URL, "123", search, NOW
        )

    def test_finland_alias_and_multilocation(self):
        job = self.parse()
        self.assertEqual(job.location.country, Country.FINLAND)
        self.assertEqual(job.location.city, "Tampere")
        self.assertEqual(job.id, "jobylon-123")
        self.assertEqual(job.company, "Cinia")
        self.assertEqual(
            job.job_url_direct, "https://emp.jobylon.com/applications/jobs/123/create/"
        )
        self.assertIn("**data**", job.description)

    def test_country_not_inferred_from_description(self):
        self.assertIsNone(
            self.parse(
                posting(
                    jobLocation={
                        "address": {
                            "addressLocality": "Stockholm",
                            "addressCountry": "SE",
                        }
                    },
                    description="Work with Finland",
                )
            )
        )

    def test_country_object_and_city_filter(self):
        job = self.parse(
            posting(
                jobLocation={
                    "address": {
                        "addressCountry": {"name": "FI"},
                        "addressLocality": "Helsinki",
                    }
                }
            ),
            location="Helsinki, Finland",
        )
        self.assertEqual(job.location.city, "Helsinki")
        self.assertIsNone(self.parse(location="Helsinki, Finland"))

    def test_missing_location_excluded_for_location_query(self):
        self.assertIsNone(self.parse(posting(jobLocation=[])))
        self.assertIsNotNone(self.parse(posting(jobLocation=[]), location=None))

    def test_date_filters_and_expiration(self):
        self.assertIsNone(self.parse(posting(datePosted="2026-01-01")))
        self.assertIsNone(self.parse(posting(datePosted=None)))
        self.assertIsNone(self.parse(posting(validThrough="2026-12-23T12:00:00Z")))
        self.assertIsNotNone(self.parse(posting(datePosted=None), hours_old=None))
        self.assertEqual(self.parse().date_posted.isoformat(), "2026-12-24")

    def test_description_formats(self):
        from jobspy.model import DescriptionFormat

        self.assertIn(
            "<strong>",
            self.parse(description_format=DescriptionFormat.HTML).description,
        )
        self.assertEqual(
            self.parse(description_format=DescriptionFormat.PLAIN).description,
            "Build data tools.",
        )

    def test_graph_and_array_and_broken_script(self):
        self.assertIsNotNone(
            self.parse({"@graph": [{"@type": "Organization"}, posting()]})
        )
        self.assertIsNotNone(self.parse([posting()]))
        broken = '<script type="application/ld+json">invalid</script>' + html(posting())
        self.assertIsNotNone(self.scraper._parse(broken, URL, "123", self.search, NOW))
        self.assertIsNone(
            self.scraper._parse("<h1>Closed</h1>", URL, "123", self.search, NOW)
        )

    def test_job_type_and_remote_filters(self):
        self.assertIsNone(self.parse(job_type=JobType.FULL_TIME))
        self.assertIsNotNone(
            self.parse(posting(employmentType="FULL_TIME"), job_type=JobType.FULL_TIME)
        )
        self.assertIsNone(self.parse(is_remote=True))
        self.assertIsNotNone(
            self.parse(posting(jobLocationType="TELECOMMUTE"), is_remote=True)
        )
        hybrid = html(posting()) + '<li class="job-detail-workspace">Hybridi</li>'
        self.assertFalse(
            self.scraper._parse(hybrid, URL, "123", self.search, NOW).is_remote
        )

    def test_sitemap_dedup_keywords_and_host(self):
        urls = [
            URL,
            URL.replace("cinia", "other"),
            URL.replace("emp.jobylon.com", "other.com"),
            URL.replace("data-engineer", "sales"),
            URL.replace("123-", "124-"),
        ]
        xml = (
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{url}</loc></url>" for url in urls)
            + "</urlset>"
        )
        self.scraper._get = Mock(return_value=response(xml))
        self.search.search_term = "data engineer"
        self.assertEqual(
            list(self.scraper._candidates(self.search)),
            [(URL, "123"), (urls[-1], "124")],
        )

    def test_invalid_sitemap_is_error(self):
        for text in ["<html>login</html>", "not xml"]:
            self.scraper._get = Mock(return_value=response(text))
            with self.assertRaises((ValueError, ET.ParseError)):
                list(self.scraper._candidates(self.search))

    def test_network_failure_and_rate_limit_are_errors(self):
        self.scraper.session.get = Mock(side_effect=requests.Timeout("timeout"))
        with self.assertRaises(requests.Timeout):
            self.scraper._get(URL)
        self.scraper.session.get = Mock(return_value=response("rate limited", 429))
        with self.assertRaisesRegex(ValueError, "429"):
            self.scraper._get(URL)

    def test_expired_and_redirect_pages_skipped(self):
        for status in [301, 302, 404]:
            self.scraper.session.get = Mock(return_value=response("", status))
            self.assertIsNone(self.scraper._get(URL))
            self.assertFalse(
                self.scraper.session.get.call_args.kwargs["allow_redirects"]
            )

    def test_offset_limit_deduction_after_filtering(self):
        self.scraper._candidates = Mock(
            return_value=iter([(URL, str(i)) for i in range(5)])
        )
        self.scraper._get = Mock(return_value=response(html(posting())))
        self.scraper._parse = Mock(
            side_effect=[None, self.parse(), self.parse(), self.parse()]
        )
        self.search.offset = 1
        self.search.results_wanted = 2
        self.assertEqual(len(self.scraper.scrape(self.search)), 2)
        self.assertEqual(self.scraper._get.call_count, 4)

    def test_request_budget_and_validation(self):
        self.scraper._candidates = Mock(return_value=iter([(URL, "123"), (URL, "124")]))
        self.scraper._get = Mock(return_value=response("<h1>Closed</h1>"))
        self.search.jobylon_max_pages = 1
        self.assertEqual(self.scraper.scrape(self.search), [])
        self.assertEqual(self.scraper._get.call_count, 1)
        with self.assertRaises(ValidationError):
            ScraperInput(jobylon_max_pages=0)

    def test_public_dataframe_integration(self):
        with patch.object(Jobylon, "scrape", return_value=[self.parse()]) as mocked:
            jobs = scrape_jobs(
                site_name="jobylon",
                location="Finland",
                country_indeed="finland",
                jobylon_max_pages=5,
            )
        self.assertEqual(jobs.iloc[0]["site"], "jobylon")
        self.assertEqual(jobs.iloc[0]["location"], "Tampere, Finland")
        self.assertEqual(mocked.call_args.args[0].jobylon_max_pages, 5)


if __name__ == "__main__":
    unittest.main()
