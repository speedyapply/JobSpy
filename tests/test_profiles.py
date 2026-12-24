"""Offline checks for source masking and reusable regional profiles."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import profile_config  # noqa: E402
import search_jobs  # noqa: E402

from jobspy import SCRAPER_MAPPING, scrape_jobs  # noqa: E402
from jobspy.jobylon import Jobylon  # noqa: E402
from jobspy.jobylon.model import Posting  # noqa: E402
from jobspy.model import Country, Site  # noqa: E402


class ProfileTests(unittest.TestCase):
    def profile(self, directory):
        return {
            "scrape": {
                "site_name": ["jobylon", "bayt"],
                "search_term": "analyst",
                "country_indeed": "uk",
                "results_wanted": 2,
            },
            "locations": [
                {"query": "London, UK", "city": "London"},
                {"query": "Manchester, UK", "city": "Manchester"},
            ],
            "disabled_sources": ["bayt"],
            "discovery_domains": {"Example": "example.com"},
            "output_directory": directory,
            "testing": {"results_wanted": 1},
        }

    def test_masking_and_settings_are_region_independent(self):
        profile = self.profile("output/custom")
        settings = profile_config.search_settings(
            profile, profile["locations"][1], testing=True
        )
        self.assertEqual(settings["site_name"], ["jobylon"])
        self.assertEqual(settings["exclude_sites"], ["bayt"])
        self.assertEqual(settings["location"], "Manchester, UK")
        self.assertEqual(
            settings["google_search_term"], "analyst jobs in Manchester, UK"
        )
        self.assertEqual(settings["country_indeed"], "uk")
        self.assertEqual(settings["results_wanted"], 1)
        self.assertEqual(
            profile_config.output_directory(profile), ROOT / "output/custom"
        )
        self.assertIn("Manchester, UK", profile_config.discovery_links(profile))

    def test_public_api_mask_prevents_instantiation(self):
        with patch.dict(
            SCRAPER_MAPPING, {Site.GLASSDOOR: unittest.mock.Mock()}
        ) as mapping:
            masked = mapping[Site.GLASSDOOR]
            jobs = scrape_jobs(site_name="glassdoor", exclude_sites=["glassdoor"])
        self.assertTrue(jobs.empty)
        masked.assert_not_called()

    def test_public_api_mask_applies_to_default_source_selection(self):
        from jobspy.model import Site

        jobs = scrape_jobs(exclude_sites=[site.value for site in Site])
        self.assertTrue(jobs.empty)

    def test_city_filter_excludes_nearby_and_missing_labels(self):
        frame = pd.DataFrame(
            {"location": ["London, UK", "Reading, UK", None, "LONDON, UK"]}
        )
        self.assertEqual(
            len(profile_config.filter_location(frame, {"city": "London"})), 2
        )
        self.assertEqual(len(profile_config.filter_location(frame, {})), 4)

    def test_generic_country_names_codes_and_configured_aliases(self):
        data = {
            "jobLocation": [
                {
                    "address": {
                        "addressLocality": "Stockholm",
                        "streetAddress": "Stockholm, Sverige",
                    }
                }
            ]
        }
        location = Jobylon._location(
            Posting.model_validate(data | {"title": "Engineer"}),
            "Stockholm, Sweden",
            {"Sverige": "Sweden"},
        )
        self.assertEqual(location.country, Country.SWEDEN)
        self.assertIsNone(
            Jobylon._location(
                Posting.model_validate(data | {"title": "Engineer"}),
                "Stockholm, Sweden",
                {},
            )
        )
        data["jobLocation"][0]["address"]["addressCountry"] = "GB"
        self.assertEqual(
            Jobylon._location(
                Posting.model_validate(data | {"title": "Engineer"}), "UK", {"GB": "UK"}
            ).country,
            Country.UK,
        )

    def test_runner_forwards_profile_filters_and_writes_deduplicated_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = self.profile(directory)
            config = Path(directory) / "profile.json"
            config.write_text(json.dumps(profile))
            frames = [
                pd.DataFrame(
                    {
                        "site": ["jobylon", "jobylon"],
                        "job_url": ["a", "b"],
                        "location": ["London, UK", "Reading, UK"],
                    }
                ),
                pd.DataFrame(
                    {
                        "site": ["jobylon"],
                        "job_url": ["c"],
                        "location": ["Manchester, UK"],
                    }
                ),
            ]
            with (
                patch.object(
                    sys, "argv", ["search_jobs.py", "--config", str(config), "--run"]
                ),
                patch("jobspy.scrape_jobs", side_effect=frames) as scrape,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                search_jobs.main()
            self.assertEqual(len(pd.read_csv(Path(directory) / "jobs.csv")), 2)
            self.assertEqual(scrape.call_args_list[0].kwargs["site_name"], ["jobylon"])
            self.assertEqual(
                scrape.call_args_list[1].kwargs["location"], "Manchester, UK"
            )

    def test_invalid_profiles_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "profile.json"
            profile = self.profile(directory)
            profile["disabled_sources"] = ["jobylon", "bayt"]
            config.write_text(json.dumps(profile))
            with self.assertRaises(ValueError):
                profile_config.load_profile(config)


if __name__ == "__main__":
    unittest.main()
