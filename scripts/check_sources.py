"""Live source diagnostics driven by a region-independent JSON profile."""

import argparse
import json
import logging
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from profile_config import (
    ROOT,
    enabled_sources,
    filter_location,
    load_profile,
    output_directory,
    search_settings,
)


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )


def worker(source, location_index, config):
    import requests
    from curl_cffi import requests as curl_requests

    from jobspy import scrape_jobs

    profile = load_profile(config)
    if source not in enabled_sources(profile):
        raise ValueError(f"Source is not enabled in profile: {source}")
    location = profile["locations"][location_index]
    settings = search_settings(profile, location, testing=True)
    settings["site_name"] = source
    output = output_directory(profile) / profile.get("testing", {}).get(
        "output_subdirectory", "source-check"
    )
    output.mkdir(parents=True, exist_ok=True)
    stem = f"{source}-{location_index}"
    events = []
    messages = []

    def observe(url, call):
        parsed = urlsplit(url)
        event = {"url": f"{parsed.scheme}://{parsed.netloc}{parsed.path}"}
        events.append(event)
        try:
            response = call()
            body = response.text[:30000]
            event.update(
                status=response.status_code,
                content_type=response.headers.get("Content-Type", ""),
            )
            event["challenge"] = any(
                term in body.lower()
                for term in (
                    "verify you are human",
                    "just a moment...",
                    "unusual traffic",
                    "access denied",
                )
            )
            final = urlsplit(response.url)
            event["redirected_to_login"] = any(
                term in final.path for term in ("/login", "/signin", "/consent")
            )
            if "json" in event["content_type"].lower():
                try:
                    payload = response.json()
                    if isinstance(payload, dict):
                        event["json_keys"] = list(payload)[:15]
                        if payload.get("errors"):
                            event["api_errors"] = str(payload["errors"])[:700]
                except ValueError:
                    event["invalid_json"] = True
            return response
        except Exception as exc:
            event["exception"] = f"{type(exc).__name__}: {exc}"[:700]
            raise
        finally:
            write_json(output / f"{stem}-http.json", events)

    original_send = requests.Session.send
    original_tls = curl_requests.Session.request

    def send(session, request, **kwargs):
        return observe(request.url, lambda: original_send(session, request, **kwargs))

    def execute(session, method, url, **kwargs):
        return observe(url, lambda: original_tls(session, method, url, **kwargs))

    requests.Session.send = send
    curl_requests.Session.request = execute

    class Capture(logging.Handler):
        def emit(self, record):
            messages.append(
                {"level": record.levelname, "message": record.getMessage()[:900]}
            )

    logger = logging.getLogger("jobspy")
    logger.handlers = [Capture()]
    logger.propagate = False

    started = time.monotonic()
    result = {
        "source": source,
        "location": location["query"],
        "location_index": location_index,
        "keyword": settings.get("search_term"),
        "requested": settings.get("results_wanted"),
    }
    try:
        jobs = scrape_jobs(**settings)
        jobs.to_csv(output / f"{stem}-raw.csv", index=False)
        # Retain exact city labels only; nearby cities and unknown locations are excluded.
        matched = filter_location(jobs, location)
        matched.to_csv(output / f"{stem}-city-only.csv", index=False)
        result.update(returned=len(jobs), city_matches=len(matched))
        result["scraper_errors"] = jobs.attrs.get("errors", {})
        result["scraper_warnings"] = jobs.attrs.get("warnings", {})
        result["sample_jobs"] = (
            jobs[["title", "company", "location", "job_url"]].to_dict("records")
            if not jobs.empty
            else []
        )
        failures = any(
            e.get("exception")
            or e.get("status", 0) >= 400
            or e.get("challenge")
            or e.get("api_errors")
            or e.get("redirected_to_login")
            for e in events
        )
        errors = bool(jobs.attrs.get("errors")) or any(
            m["level"] in ("ERROR", "CRITICAL") for m in messages
        )
        confirmed_empty = (
            source == "jobylon"
            and bool(events)
            and not any(m["level"] == "WARNING" for m in messages)
        )
        result["status"] = (
            ("jobs_with_errors" if failures or errors else "jobs")
            if len(jobs)
            else (
                "request_or_scraper_error"
                if failures or errors
                else "empty"
                if confirmed_empty
                else "empty_unverified"
            )
        )
    except Exception as exc:
        result.update(
            status="exception",
            returned=0,
            city_matches=0,
            exception=f"{type(exc).__name__}: {exc}"[:1200],
        )
    result.update(
        seconds=round(time.monotonic() - started, 2), http=events, logs=messages
    )
    write_json(output / f"{stem}.json", result)
    return result


def run_one(source, location_index, config, profile, output):
    timeout = profile.get("testing", {}).get("timeout_seconds", 90)
    identity = {
        "source": source,
        "location": profile["locations"][location_index]["query"],
        "location_index": location_index,
    }
    try:
        process = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--config",
                str(config),
                "--worker",
                source,
                str(location_index),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        path = output / f"{source}-{location_index}.json"
        if process.returncode == 0 and path.exists():
            return json.loads(path.read_text())
        return {
            **identity,
            "status": "worker_error",
            "exception": process.stderr[-1500:],
        }
    except subprocess.TimeoutExpired:
        path = output / f"{source}-{location_index}-http.json"
        return {
            **identity,
            "status": f"timeout_{timeout}s",
            "http": json.loads(path.read_text()) if path.exists() else [],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--preview", action="store_true", help="Show the test matrix without requests"
    )
    parser.add_argument("--worker", nargs=2, metavar=("SOURCE", "LOCATION_INDEX"))
    args = parser.parse_args()
    profile = load_profile(args.config)
    config = args.config.resolve()
    output = output_directory(profile) / profile.get("testing", {}).get(
        "output_subdirectory", "source-check"
    )
    if args.preview:
        print(
            json.dumps(
                [
                    search_settings(profile, location, testing=True)
                    for location in profile["locations"]
                ],
                indent=2,
            )
        )
        return
    output.mkdir(parents=True, exist_ok=True)
    if args.worker:
        worker(args.worker[0], int(args.worker[1]), config)
        return
    results = []
    with ThreadPoolExecutor(
        max_workers=profile.get("testing", {}).get("workers", 3)
    ) as executor:
        futures = [
            executor.submit(run_one, source, index, config, profile, output)
            for source in enabled_sources(profile)
            for index in range(len(profile["locations"]))
        ]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            print(
                f"{result['source']:14} {result['location']:25} {result['status']:25} returned={result.get('returned', '?')} city-only={result.get('city_matches', '?')}",
                flush=True,
            )
            write_json(
                output / "report.json",
                {"tested_at": datetime.now(timezone.utc), "results": results},
            )
    render_report(json.loads((output / "report.json").read_text()), profile, output)


def render_report(report, profile, output):
    lines = [
        "# Live source validation",
        "",
        f"Tested at: {report['tested_at']}",
        "",
        f"Keyword: {profile['scrape'].get('search_term', '')}",
        "Locations and source exclusions are taken from the supplied profile.",
        "",
        "| Source | Location | Returned | City matches | Status | HTTP |",
        "|---|---|---:|---:|---|---|",
    ]
    for row in sorted(
        report["results"], key=lambda value: (value["source"], value["location_index"])
    ):
        codes = sorted({str(e["status"]) for e in row.get("http", []) if "status" in e})
        lines.append(
            f"| {row['source']} | {row['location']} | {row.get('returned', '?')} | {row.get('city_matches', '?')} | {row['status']} | {'/'.join(codes) or 'no response'} |"
        )
        if row.get("exception"):
            lines.append(f"\nError: {row['exception']}\n")
        if row.get("scraper_errors"):
            lines.append(f"\nSource errors: {json.dumps(row['scraper_errors'])}\n")
        if row.get("scraper_warnings"):
            lines.append(f"\nSource warnings: {json.dumps(row['scraper_warnings'])}\n")
    lines.extend(
        [
            "",
            "Counts are bounded samples and may overlap across sources. City matching checks the published location label, not independently verified work arrangements. Keyword relevance follows source search semantics.",
            "",
            "An unverified empty result does not confirm absence of vacancies. Request failures must not be interpreted as no vacancies. Jobylon keyword search matches URL slugs, within its configured page budget.",
            "",
            "Per-search JSON contains HTTP summaries, exceptions, logs and samples. Raw and city-filtered CSVs are saved separately. Discovery-only links are not native scraper tests.",
        ]
    )
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
