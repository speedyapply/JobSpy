"""Preview a configured search, or fetch jobs with --run."""

import argparse
import json
from pathlib import Path

from profile_config import (
    discovery_links,
    filter_location,
    load_profile,
    output_directory,
    search_settings,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run", action="store_true", help="Fetch jobs and write CSV")
    args = parser.parse_args()
    profile = load_profile(args.config)
    links = discovery_links(profile)
    print(
        json.dumps(
            {
                "searches": [
                    search_settings(profile, location)
                    for location in profile["locations"]
                ],
                "discovery_links": links,
            },
            indent=2,
        )
    )
    if not args.run:
        return

    import pandas as pd

    from jobspy import scrape_jobs

    output = output_directory(profile)
    output.mkdir(parents=True, exist_ok=True)
    (output / "discovery-links.json").write_text(
        json.dumps(links, indent=2) + "\n", encoding="utf-8"
    )
    frames = []
    reports = []
    for location in profile["locations"]:
        raw = scrape_jobs(**search_settings(profile, location))
        matched = filter_location(raw, location)
        frames.append(matched)
        reports.append(
            {
                "location": location["query"],
                "returned": len(raw),
                "city_matches": len(matched),
                "errors": raw.attrs.get("errors", {}),
                "warnings": raw.attrs.get("warnings", {}),
            }
        )
    (output / "search-report.json").write_text(
        json.dumps(reports, indent=2) + "\n", encoding="utf-8"
    )
    frames = [frame for frame in frames if not frame.empty]
    jobs = (
        pd.concat(frames, ignore_index=True).drop_duplicates(subset=["site", "job_url"])
        if frames
        else pd.DataFrame()
    )
    jobs.to_csv(output / "jobs.csv", index=False)
    print(f"Saved {len(jobs)} jobs to {output / 'jobs.csv'}")


if __name__ == "__main__":
    main()
