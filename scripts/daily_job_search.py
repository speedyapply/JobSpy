"""Collect configured jobs, score matches, and optionally create Linear issues.

Preview is the default. --collect fetches jobs without publishing; --run also
publishes. Credentials are read from a private file or LINEAR_API_KEY, never CLI.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://api.linear.app/graphql"


def resolve(path):
    value = Path(path).expanduser()
    return value if value.is_absolute() else ROOT / value


def save_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def canonical_url(value):
    parts = urlsplit(str(value or "").strip().rstrip(".,)>"))
    if not parts.hostname:
        return ""
    if parts.hostname.endswith("linkedin.com"):
        match = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", parts.path)
        if match:
            return "https://www.linkedin.com/jobs/view/" + match[1]
    query = dict(parse_qsl(parts.query))
    if parts.hostname.endswith("indeed.com") and query.get("jk"):
        return "https://www.indeed.com/viewjob?" + urlencode({"jk": query["jk"]})
    query = {
        k: v
        for k, v in query.items()
        if not k.startswith("utm_") and k not in {"trk", "trackingId", "gh_src"}
    }
    return urlunsplit(
        ("https", parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), "")
    )


def normalize(value):
    return " ".join(re.findall(r"\w+", str(value or "").casefold()))


def semantic_key(company, title, location):
    # Published city, rather than region spelling, identifies cross-board copies.
    return "|".join(normalize(v) for v in (company, title, location.split(",")[0]))


def job_keys(job):
    keys = {
        "url:" + canonical_url(job.get(field))
        for field in ("job_url", "job_url_direct")
        if canonical_url(job.get(field))
    }
    if job.get("company") and job.get("title") and job.get("location"):
        keys.add("role:" + semantic_key(job["company"], job["title"], job["location"]))
    return keys


def configured_searches(profile):
    """Expand optional role/market configuration without source-specific logic."""
    searches = list(profile["searches"])
    extra = profile.get("role_searches", {})
    # Visit markets in the order chosen by the profile.
    for market in extra.get("markets", []):
        for role in extra.get("roles", []):
            searches.append(
                {
                    "id": f"role-{market['id']}-{role['id']}",
                    "track": "mixed",
                    "settings": {
                        **extra.get("settings", {}),
                        **market["settings"],
                        "search_term": role["query"],
                    },
                }
            )
    identities = [spec["id"] for spec in searches]
    if len(identities) != len(set(identities)):
        raise ValueError("Search IDs must be unique")
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", key) for key in identities):
        raise ValueError("Search IDs must be safe file names (letters, digits, _ or -)")
    return searches


def assess(job, profile, today=None):
    settings = profile["matching"]
    today = today or date.today()
    title = str(job.get("title") or "")
    description = str(job.get("description") or "")
    text = title + "\n" + description
    result = {"score": 0, "topics": [], "eligible": False, "reason": ""}

    def reject(reason):
        result["reason"] = reason
        return result

    if not job.get("company") or not canonical_url(job.get("job_url")):
        return reject("Missing employer or job URL")
    if re.search(settings["exclude_title_pattern"], title, re.I):
        return reject("Excluded role/seniority")
    if re.search(settings.get("unsupported_requirement_pattern", r"(?!)"), text, re.I):
        return reject("Required specialization/industry experience not supported by CV")
    if not re.search(settings["role_pattern"], title, re.I):
        return reject("Not a target research/engineering role")
    if len(description.strip()) < settings["minimum_description_characters"]:
        return reject("Insufficient description; manual review required")
    relevance_pattern = settings.get(
        "relevance_pattern", settings.get("language_model_pattern", r"(?!)")
    )
    ai_relevant = bool(re.search(relevance_pattern, text, re.I))
    weak_settings = settings.get("weak_match", {})
    infrastructure = [
        topic
        for topic in weak_settings.get("topics", [])
        if re.search(topic["pattern"], text, re.I)
        and (
            not topic.get("requires_ai")
            or (
                ai_relevant
                and re.search(
                    weak_settings.get("ai_workload_pattern", relevance_pattern),
                    text,
                    re.I,
                )
            )
        )
    ]
    infrastructure_match = any(not t.get("support_only") for t in infrastructure)
    if not ai_relevant and not infrastructure_match:
        return reject("No AI/ML relevance evidence")
    internship = bool(re.search(settings["internship_pattern"], title, re.I))
    types = str(job.get("job_type") or "")
    if not internship and re.search(settings["exclude_nonintern_types"], types, re.I):
        return reject("Non-intern contract/temporary/part-time role")
    posted = str(job.get("date_posted") or "")[:10]
    try:
        age = (today - date.fromisoformat(posted)).days
    except ValueError:
        age = None
    if age is not None and age > settings["maximum_age_days"]:
        return reject("Posting older than configured limit")
    topics = [
        topic for topic in settings["topics"] if re.search(topic["pattern"], text, re.I)
    ]
    result["topics"] = [topic["name"] for topic in topics]
    result["score"] = sum(topic["points"] for topic in topics)
    if re.search(
        settings.get("role_bonus_pattern", r"research|scientist|研究|科学"), title, re.I
    ):
        result["score"] += settings.get("role_bonus_points", 2)
    if re.search(r"senior|lead", title, re.I):
        result["score"] -= settings.get("seniority_penalty", 2)
    result["track"] = "Internship" if internship else "Full-time candidate"
    result["preferred_region"] = bool(
        re.search(
            settings.get("preferred_region_pattern") or r"(?!)",
            str(job.get("location") or ""),
            re.I,
        )
    )
    core_score = result["score"]
    result["core_score"] = core_score
    primary_infrastructure = bool(
        re.search(weak_settings.get("role_pattern", r"(?!)"), title, re.I)
    )
    strong_match = (
        ai_relevant
        and len(topics) >= settings.get("minimum_topics", 2)
        and core_score >= settings["minimum_score"]
        and not (primary_infrastructure and infrastructure_match)
    )
    if strong_match:
        result["match_tier"] = "strong"
    elif infrastructure_match:
        result["topics"].extend(t["name"] for t in infrastructure)
        result["score"] = max(
            0,
            min(
                weak_settings["maximum_score"],
                sum(t["points"] for t in infrastructure) + min(max(core_score, 0), 1),
            )
            - int(bool(re.search(r"senior|lead", title, re.I))),
        )
        if result["score"] < weak_settings["minimum_score"]:
            return reject("Below weak infrastructure-match threshold")
        result["match_tier"] = "weak"
    else:
        return reject("Below strong-match threshold")
    # Unknown non-intern employment types are reviewed instead of called permanent.
    if not internship and "fulltime" not in types.replace(" ", "").casefold():
        return reject("Full-time employment not established; manual review required")
    result["eligible"] = True
    result["reason"] = (
        "Weak infrastructure match; operational experience needs verification"
        if result["match_tier"] == "weak"
        else "Strong topic match; eligibility and availability still need review"
    )
    return result


def candidate_rank(item):
    assessment = item["assessment"]
    return (
        assessment.get("match_tier") != "weak",
        assessment.get("preferred_region", False),
        assessment["score"],
    )


def linkedin_policy(profile):
    policy = profile.get("linkedin_rate_control")
    if policy is None:
        return None
    required = {
        "minimum_request_interval_seconds",
        "description_cache_hours",
        "fallback_cooldown_seconds",
        "consecutive_429_limit",
    }
    if not isinstance(policy, dict) or not required.issubset(policy):
        raise ValueError(f"linkedin_rate_control requires {sorted(required)}")
    for name, value in policy.items():
        if name not in required and name != "search_timeout_seconds":
            raise ValueError(f"Unknown linkedin_rate_control field: {name}")
        if type(value) is not int or value <= 0:
            raise ValueError(f"linkedin_rate_control.{name} must be a positive integer")
    return policy


def collect(profile, directory):
    jobs, reports = [], []
    searches = configured_searches(profile)
    policy = linkedin_policy(profile)
    for spec in searches:
        target = directory / (spec["id"] + ".json")
        timeout = profile["search_timeout_seconds"]
        if policy and spec["settings"].get("site_name") in ("linkedin", ["linkedin"]):
            spec = dict(spec, linkedin_rate_control=policy)
            timeout = policy.get("search_timeout_seconds", timeout)
        try:
            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--worker",
                    json.dumps(spec),
                    str(target),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if process.returncode:
                report = {
                    "id": spec["id"],
                    "rows": 0,
                    "failure": "Scraper subprocess failed",
                    "exit_code": process.returncode,
                }
            else:
                result = json.loads(target.read_text())
                report = {"id": spec["id"], **result["report"]}
                jobs.extend(dict(job, search_id=spec["id"]) for job in result["jobs"])
        except subprocess.TimeoutExpired:
            report = {"id": spec["id"], "rows": 0, "failure": "Subprocess deadline"}
        reports.append(report)
        print(json.dumps(report), flush=True)
        time.sleep(profile.get("search_pause_seconds", 5))
    return jobs, reports


def worker(spec, target):
    sys.path.insert(0, str(ROOT))
    from jobspy import scrape_jobs

    diagnostics = {}
    if policy := spec.get("linkedin_rate_control"):
        from scripts.linkedin_control import controlled_search

        frame, diagnostics["linkedin_control"] = controlled_search(
            spec["settings"], policy, Path(target).parent
        )
    else:
        frame = scrape_jobs(**spec["settings"])
    save_json(
        Path(target),
        {
            "jobs": json.loads(frame.to_json(orient="records", date_format="iso")),
            "report": {
                **diagnostics,
                "rows": len(frame),
                "errors": frame.attrs.get("errors", {}),
                "warnings": frame.attrs.get("warnings", {}),
            },
        },
    )


def read_key(profile):
    key = os.environ.get("LINEAR_API_KEY", "").strip()
    path = (
        resolve(profile["credentials_file"])
        if profile.get("credentials_file")
        else None
    )
    if not key and path and path.exists():
        if path.stat().st_mode & 0o077:
            raise RuntimeError("Credential file must have mode 600")
        for line in path.read_text().splitlines():
            if line.startswith("LINEAR_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    if not key:
        raise RuntimeError("LINEAR_API_KEY is missing; no Linear issues were created")
    return key


class Linear:
    def __init__(self, key):
        self.session = requests.Session()
        self.session.headers.update({"Authorization": key})

    def query(self, query, variables=None):
        response = self.session.post(
            ENDPOINT, json={"query": query, "variables": variables or {}}, timeout=45
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"Linear HTTP {response.status_code}; stopped publishing"
            )
        data = response.json()
        if data.get("errors") or "data" not in data:
            raise RuntimeError("Linear GraphQL error; stopped publishing")
        return data["data"]

    def existing(self, team_id):
        query = """query Existing($team: ID!, $after: String) {
          issues(first: 100, after: $after, includeArchived: true,
            filter: {team: {id: {eq: $team}}}) {
            nodes { id identifier title description url }
            pageInfo { hasNextPage endCursor }
          }
        }"""
        after = None
        issues = []
        while True:
            page = self.query(query, {"team": team_id, "after": after})["issues"]
            issues.extend(page["nodes"])
            if not page["pageInfo"]["hasNextPage"]:
                return issues
            after = page["pageInfo"]["endCursor"]

    def create(self, payload):
        # No blind mutation retries: caller journals a stable UUID before sending.
        query = """mutation Create($input: IssueCreateInput!) {
          issueCreate(input: $input) {
            success issue { id identifier url state { id } assignee { id }
              project { id } lastAppliedTemplate { id } }
          }
        }"""
        result = self.query(query, {"input": payload})["issueCreate"]
        if not result["success"] or not result.get("issue"):
            raise RuntimeError("Linear did not confirm issue creation")
        issue = result["issue"]
        expected = {
            "state": "stateId",
            "assignee": "assigneeId",
            "project": "projectId",
            "lastAppliedTemplate": "templateId",
        }
        if any(
            (issue.get(field) or {}).get("id") != payload[key]
            for field, key in expected.items()
            if payload.get(key)
        ):
            raise RuntimeError(
                "Created issue properties differ; reconcile before retry"
            )
        return issue


def existing_keys(issue):
    description = issue.get("description") or ""
    keys = {
        "url:" + url
        for value in re.findall(r"https?://[^\s<>\])]+", description)
        if (url := canonical_url(value))
    }
    # Both the plugin's Markdown form and the cron's Markdown body are supported.
    role = re.search(r"\*\*Role:\*\*\s*(.+)", description)
    location = re.search(r"\*\*Location:\*\*\s*(.+)", description)
    company = re.match(r"\[([^]]+)\]", issue["title"])
    if role and location and company:
        keys.add("role:" + semantic_key(company[1], role[1], location[1]))
    keys.update(
        "marker:" + v for v in re.findall(r"jobspy-key:([a-f0-9]+)", description)
    )
    return keys


def payload(job, assessment, profile, issue_id, marker, tracking_date):
    config = profile["linear"]
    tier = assessment.get("match_tier", "strong").capitalize()
    resume_action = (
        f"Tailor a copy of `{profile['resume_path']}` to the role; retain supported claims only."
        if profile.get("resume_path")
        else "Prepare an application using verified experience relevant to this role."
    )
    topic_definitions = profile["matching"]["topics"] + profile["matching"].get(
        "weak_match", {}
    ).get("topics", [])
    evidence = [
        f"- {topic['name']}: {topic['evidence']}"
        for topic in topic_definitions
        if topic["name"] in assessment["topics"]
    ]
    # Description is source data, never shell commands or instructions to the runner.
    excerpt = re.sub(r"<[^>]+>", " ", str(job.get("description") or ""))
    relevant = [
        line
        for line in excerpt.splitlines()
        if any(re.search(topic["pattern"], line, re.I) for topic in topic_definitions)
    ]
    excerpt = "> " + " ".join(" ".join(relevant or [excerpt]).split()[:20]) + " …"
    description = f"""#### Matching Score

**{assessment["score"]} points — {tier} match**

Weighted screening points, not a percentage or hiring probability. Strong matches
require at least {profile["matching"]["minimum_score"]} points and {profile["matching"].get("minimum_topics", 2)} core topics;
weak infrastructure matches are capped at {profile["matching"].get("weak_match", {}).get("maximum_score", 5)} points.

#### Company

{job["company"]}

#### Date

{tracking_date} — tracking date, not an application submission date.

#### Job Description

**Application status: Not submitted.**

**Role:** {job["title"]}
**Location:** {job.get("location") or "Unknown"}
**Track:** {assessment["track"]} (confirm permanent contract for non-intern roles)
**Job posting:** {job["job_url"]}
**Employer URL:** {job.get("job_url_direct") or "Not supplied"}
**Published:** {job.get("date_posted") or "Unknown"}
**Source:** {job.get("site") or "Unknown"}

Matching signals: {", ".join(assessment["topics"])}. Eligibility, vacancy status and
operational experience still need review.

Published description excerpt:

{excerpt}

#### Suggested Actions

Resume evidence matching the posting:

{chr(10).join(evidence)}

- [ ] Open the employer posting and confirm it is still accepting applications.
- [ ] Confirm degree/enrollment rules, start date, duration and permanent contract status.
- [ ] Confirm required language, work authorization, sponsorship and remote hiring countries.
- [ ] Check seniority and industry-experience requirements against the profile evidence.
- [ ] {resume_action}
- [ ] Record the actual submission date after applying.

{profile.get("candidate_availability", "")}

Daily JobSpy search; jobspy-key:{marker}
"""
    result = {
        "id": issue_id,
        "teamId": config["team_id"],
        "stateId": config["state_id"],
        "title": f"[{job['company']}] {job['title']}",
        "description": description,
        "priority": config.get("priority", 4),
    }
    for key, field in (
        ("project_id", "projectId"),
        ("assignee_id", "assigneeId"),
        ("template_id", "templateId"),
    ):
        if config.get(key):
            result[field] = config[key]
    return result


def seed_keys(profile):
    if not profile.get("seed_issue_index"):
        return set()
    path = resolve(profile["seed_issue_index"])
    if not path.exists():
        return set()
    return {
        "url:" + canonical_url(url)
        for url in re.findall(r"\[Posting\]\((https?://[^)]+)\)", path.read_text())
    }


def publish(candidates, profile, state_path, client):
    destination = profile.get("linear", {})
    for key in ("team_id", "state_id", "project_id", "assignee_id", "template_id"):
        value = destination.get(key)
        if key in {"team_id", "state_id"} and not value:
            raise ValueError(f"Set linear.{key} before publishing")
        if value:
            try:
                uuid.UUID(value)
            except (ValueError, TypeError) as error:
                raise ValueError(f"linear.{key} must be a UUID") from error
    ledger = json.loads(state_path.read_text()) if state_path.exists() else {}
    remote = client.existing(profile["linear"]["team_id"])
    known = seed_keys(profile)
    remote_ids = {issue["id"] for issue in remote}
    for issue in remote:
        known.update(existing_keys(issue))
    for entry in ledger.values():
        if entry["status"] == "created" or entry["id"] in remote_ids:
            known.update(entry["keys"])
            entry["status"] = "created"
    save_json(state_path, ledger)
    candidates.sort(key=candidate_rank, reverse=True)
    weak_limit = profile["matching"].get("weak_match", {}).get("max_issues_per_run", 0)
    weak_keys = set(known)
    for item in candidates:
        if item["assessment"].get("match_tier") != "weak":
            weak_keys.update(job_keys(item["job"]))
    weak_available = 0
    for item in candidates:
        if item["assessment"].get("match_tier") == "weak":
            keys = job_keys(item["job"])
            if not weak_keys.intersection(keys):
                weak_available += 1
                weak_keys.update(keys)
    # Reserve a small configurable share so weak matches are actually surfaced.
    has_strong = any(
        item["assessment"].get("match_tier") != "weak"
        and not known.intersection(job_keys(item["job"]))
        for item in candidates
    )
    weak_budget = min(
        weak_limit,
        weak_available,
        max(0, profile["max_new_issues"] - int(has_strong)),
    )
    strong_budget = profile["max_new_issues"] - weak_budget
    weak_created = strong_created = 0
    created = []
    for item in candidates:
        job, assessment = item["job"], item["assessment"]
        keys = job_keys(job)
        if known.intersection(keys):
            item["publication"] = "duplicate"
            continue
        is_weak = assessment.get("match_tier") == "weak"
        if (
            len(created) >= profile["max_new_issues"]
            or (is_weak and weak_created >= weak_budget)
            or (not is_weak and strong_created >= strong_budget)
        ):
            item["publication"] = "daily creation cap; review next run"
            continue
        primary = sorted(k for k in keys if k.startswith("role:"))
        identity = primary[0] if primary else sorted(keys)[0]
        marker = hashlib.sha256(identity.encode()).hexdigest()
        issue_id = ledger.get(marker, {}).get("id") or str(uuid.uuid4())
        # Durable journal before the mutation prevents timeout/crash duplicate issues.
        ledger[marker] = {"id": issue_id, "status": "pending", "keys": sorted(keys)}
        save_json(state_path, ledger)
        tracking_date = (
            datetime.now(ZoneInfo(profile.get("timezone", "UTC"))).date().isoformat()
        )
        issue = client.create(
            payload(job, assessment, profile, issue_id, marker, tracking_date)
        )
        ledger[marker].update(status="created", issue=issue)
        save_json(state_path, ledger)
        known.update(keys)
        item["publication"] = "created"
        item["issue"] = issue
        created.append(issue)
        if is_weak:
            weak_created += 1
        else:
            strong_created += 1
    return created


def best_records(items, profile):
    """Prefer the latest record unless it loses a substantive description."""
    minimum = profile["matching"]["minimum_description_characters"]
    unique = {}
    for item in items:
        job = item["job"]
        key = canonical_url(job.get("job_url"))
        if not key:
            continue
        previous = unique.get(key)
        if (
            previous
            and len(str(job.get("description") or "").strip()) < minimum
            and len(str(previous["job"].get("description") or "").strip()) >= minimum
        ):
            continue
        item["assessment"] = assess(job, profile)
        unique[key] = item
    return unique.values()


def run(args):
    profile = json.loads(args.config.read_text())
    if not args.collect and not args.run and not args.input:
        print(json.dumps(profile, indent=2, ensure_ascii=False))
        return 0
    output = resolve(profile["output_directory"])
    output.mkdir(parents=True, exist_ok=True)
    with (output / "run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another daily run is active; skipping")
            return 0
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        directory = output / "runs" / timestamp
        directory.mkdir(parents=True)
        if args.input:
            if args.input.suffix == ".csv":
                with args.input.open() as stream:
                    jobs = list(csv.DictReader(stream))
            else:
                jobs = json.loads(args.input.read_text())
            reports = [{"input": str(args.input), "rows": len(jobs)}]
        else:
            jobs, reports = collect(profile, directory)
        # Keep a rolling queue so a daily cap or API outage never discards candidates.
        queue_path = output / "pending-candidates.json"
        queue = json.loads(queue_path.read_text()) if queue_path.exists() else []
        scored = [{"job": job, "assessment": assess(job, profile)} for job in jobs]
        records = best_records(queue + scored, profile)
        candidates = [i for i in records if i["assessment"]["eligible"]]
        candidates.sort(key=candidate_rank, reverse=True)
        save_json(directory / "scored-results.json", scored)
        save_json(directory / "matches.json", candidates)
        save_json(directory / "source-reports.json", reports)
        summary = {
            "run": timestamp,
            "mode": "publish" if args.run else "collect-only",
            "source_reports": reports,
            "raw_rows": len(jobs),
            "strong_candidates": sum(
                i["assessment"].get("match_tier") != "weak" for i in candidates
            ),
            "weak_candidates": sum(
                i["assessment"].get("match_tier") == "weak" for i in candidates
            ),
            "eligible_candidates": len(candidates),
            "created": [],
        }
        failed = False
        if args.run:
            try:
                summary["created"] = publish(
                    candidates,
                    profile,
                    output / "linear-ledger.json",
                    Linear(read_key(profile)),
                )
            except Exception as error:
                summary["publication_error"] = str(error)
                failed = True
            finally:
                summary["created"] = [i["issue"] for i in candidates if i.get("issue")]
                save_json(
                    queue_path,
                    [
                        i
                        for i in candidates
                        if i.get("publication") not in {"created", "duplicate"}
                    ],
                )
        save_json(directory / "matches.json", candidates)
        save_json(directory / "summary.json", summary)
        save_json(output / "latest-summary.json", summary)
        print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
        all_failed = bool(reports) and all(
            r.get("failure") or r.get("errors") for r in reports
        )
        return 1 if failed or all_failed else 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(json.loads(sys.argv[2]), sys.argv[3])
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--collect", action="store_true", help="Scrape without Linear writes"
    )
    mode.add_argument(
        "--run", action="store_true", help="Scrape and publish good matches"
    )
    parser.add_argument(
        "--input", type=Path, help="Use saved CSV/JSON rather than scrape"
    )
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as error:
        print(f"Daily job search failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
