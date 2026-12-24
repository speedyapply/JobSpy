"""Shared, region-independent profile handling for command-line helpers."""

import json
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]


def load_profile(path):
    profile = json.loads(Path(path).read_text(encoding="utf-8"))
    if not profile.get("locations"):
        raise ValueError("Profile requires at least one configured location")
    for location in profile["locations"]:
        if not location.get("query"):
            raise ValueError("Each location requires a query")
    if not enabled_sources(profile):
        raise ValueError("Profile has no enabled sources")
    return profile


def enabled_sources(profile):
    sources = profile["scrape"]["site_name"]
    if isinstance(sources, str):
        sources = [sources]
    excluded = set(profile.get("disabled_sources", [])) | set(
        profile["scrape"].get("exclude_sites", [])
    )
    return list(dict.fromkeys(source for source in sources if source not in excluded))


def search_settings(profile, location, testing=False):
    settings = dict(profile["scrape"])
    settings["site_name"] = enabled_sources(profile)
    settings["exclude_sites"] = list(
        dict.fromkeys(
            profile.get("disabled_sources", []) + settings.get("exclude_sites", [])
        )
    )
    settings["location"] = location["query"]
    if testing:
        for key in ("results_wanted", "hours_old", "jobylon_max_pages"):
            if key in profile.get("testing", {}):
                settings[key] = profile["testing"][key]
    settings["google_search_term"] = profile.get(
        "google_search_template", "{search_term} jobs in {location}"
    ).format(search_term=settings.get("search_term", ""), location=location["query"])
    return settings


def output_directory(profile):
    path = Path(profile.get("output_directory", "output/jobs"))
    return path if path.is_absolute() else ROOT / path


def filter_location(jobs, location):
    if jobs.empty or not location.get("city"):
        return jobs
    matches = (
        jobs.location.fillna("")
        .str.split(",")
        .str[0]
        .str.strip()
        .str.casefold()
        .eq(location["city"].casefold())
    )
    return jobs[matches]


def discovery_links(profile):
    return {
        location["query"]: {
            name: "https://www.google.com/search?"
            + urlencode(
                {
                    "q": f"site:{domain} {profile['scrape'].get('search_term', '')} {location['query']}"
                }
            )
            for name, domain in profile.get("discovery_domains", {}).items()
        }
        for location in profile["locations"]
    }
