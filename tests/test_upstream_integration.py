"""Exercise the new main contracts rather than the old branch's interfaces."""

import contextlib
import importlib.util
import io
import unittest
from unittest.mock import patch

from jobspy import SCRAPER_MAPPING, scrape_jobs
from jobspy.cli import main
from jobspy.jobylon import Jobylon
from jobspy.model import JobPost, Location, Site


class UpstreamIntegrationTests(unittest.TestCase):
    def job(self):
        return JobPost(
            id="jobylon-123",
            title="Engineer",
            company="Example",
            location=Location(city="London", country="uk"),
            job_url="https://emp.jobylon.com/jobs/123-example-engineer/",
        )

    def test_registered_source_and_new_flat_serialization(self):
        self.assertIs(SCRAPER_MAPPING[Site.JOBYLON], Jobylon)
        with patch.object(Jobylon, "scrape", return_value=[self.job()]):
            jobs = scrape_jobs(site_name="jobylon")
        self.assertEqual(jobs.iloc[0]["company"], "Example")
        self.assertEqual(jobs.iloc[0]["location"], "London, UK")
        self.assertEqual(jobs.attrs, {"errors": {}, "warnings": {}})

    def test_failures_use_upstream_dataframe_attrs(self):
        with patch.object(
            Jobylon, "_get", side_effect=ValueError("response status code 403")
        ):
            jobs = scrape_jobs(site_name="jobylon")
        self.assertTrue(jobs.empty)
        self.assertIn("403", jobs.attrs["errors"]["jobylon"])

    def test_input_validation_happens_before_requests(self):
        with patch.object(Jobylon, "scrape") as scrape:
            with self.assertRaisesRegex(ValueError, "jobylon_max_pages"):
                scrape_jobs(site_name="jobylon", jobylon_max_pages=0)
        scrape.assert_not_called()

    def test_cli_selects_source_and_forwards_budget(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(Jobylon, "scrape", return_value=[self.job()]) as scrape,
            patch("jobspy.cli.signal.signal"),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = main(["engineer", "--site", "jobylon", "--jobylon-max-pages", "3"])
        self.assertEqual(code, 0)
        self.assertIn('"site":"jobylon"', stdout.getvalue())
        self.assertEqual(scrape.call_args.args[0].jobylon_max_pages, 3)

    def test_cli_failed_source_has_nonzero_exit(self):
        with (
            patch.object(Jobylon, "_get", side_effect=ValueError("blocked")),
            patch("jobspy.cli.signal.signal"),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["engineer", "--site", "jobylon"]), 1)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP extra is optional")
    def test_mcp_lists_jobylon_and_keeps_details(self):
        from typing import get_args

        from jobspy import mcp

        self.assertIn("jobylon", get_args(mcp.Board))
        with patch.object(Jobylon, "scrape", return_value=[self.job()]) as scrape:
            result = mcp.search_jobs(
                site_name=["jobylon"],
                jobylon_max_pages=3,
                jobylon_location_aliases={"GB": "UK"},
            )
        payload = result.structured_content
        self.assertEqual(payload["counts"]["jobylon"], 1)
        self.assertEqual(
            scrape.call_args.args[0].jobylon_location_aliases, {"GB": "UK"}
        )
        details = mcp.get_job_details(payload["search_id"], ["jobylon-123"])
        self.assertEqual(details.structured_content["jobs"][0]["company"], "Example")


if __name__ == "__main__":
    unittest.main()
