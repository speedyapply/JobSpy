# Scheduled searches and Linear tracking

`scripts/daily_job_search.py` adds an optional, profile-driven workflow around the
normal `scrape_jobs()` API: collect listings, score configured interests, retain
matches and create deduplicated Linear issues. Library defaults stay the same.
No new runtime dependency is required. The runner and shell wrapper
target Linux/WSL and other environments with `fcntl` and GNU `timeout`.

## Configure a search

```sh
uv sync --locked --all-extras
mkdir -p output/my-search
cp config/daily-search.example.json output/my-search/profile.json

# Preview only: no source requests or Linear writes.
uv run --locked scripts/daily_job_search.py --config output/my-search/profile.json

# Collect and score, without contacting Linear.
uv run --locked scripts/daily_job_search.py --config output/my-search/profile.json --collect
```

The example's topics and evidence are illustrative, not claims about a real
candidate. Replace the search terms, evidence, availability, locations and thresholds
before using it to publish issues. Files under `output/` are ignored by Git, making
it a suitable location for personal configurations and results.

| Setting | Meaning |
|---|---|
| `searches` | Explicit searches: unique `id`, optional `track`, and `settings` passed to `scrape_jobs()` |
| `role_searches` | Optional matrix of `roles` (`id`, `query`), `markets` (`id`, `settings`) and shared `settings`, appended to explicit searches |
| `output_directory` | Persistent reports, candidate queue, lock and Linear ledger; relative paths resolve from the repository root |
| `search_timeout_seconds` | Subprocess deadline for each source search |
| `search_pause_seconds` | Delay between searches; the runner uses one worker |
| `max_new_issues` | Overall creation limit for each run |
| `timezone` | IANA timezone for issue tracking dates; defaults to UTC |
| `resume_path` | Optional reference included in the preparation checklist |
| `candidate_availability` | Optional, verified text included in the issue |
| `credentials_file` | Optional private key file; `LINEAR_API_KEY` overrides it |
| `seed_issue_index` | Optional Markdown index with `[Posting](URL)` links for previously tracked vacancies |

When multiple records share a canonical URL, the latest record wins unless its
description falls below `matching.minimum_description_characters` and the earlier
one meets that threshold. This also protects complete records in the pending queue.

Profiles control all interests and regional decisions. `matching.relevance_pattern`
selects the domain; `role_pattern` selects titles; exclusions and unsupported
requirements are regular expressions. The older `language_model_pattern` key is
accepted for existing profiles. Search IDs allow letters, digits, underscores and
hyphens and must be unique.

`matching.topics` assigns names, regex patterns, points and candidate evidence.
Strong matches need `minimum_topics` and `minimum_score`. A matching title gets
`role_bonus_points` (default 2); senior/lead titles lose `seniority_penalty` (default
2). `preferred_region_pattern` is optional and favors locations within each tier.

The optional `weak_match` configuration defines secondary interests, their score
range and a small reserved share of creation slots. Its `topics` can require domain
relevance (`requires_ai`) or be supporting signals only (`support_only`). The example
uses AI public-cloud and compute-cluster interests; replace these to suit another
profile. Supporting tools alone cannot qualify a listing. Infrastructure scoring
is capped separately, so a secondary interest cannot outrank a strong core match.

Scores are weighted screening points, not percentages or hiring probabilities.
The first section of every generated issue shows its score and strong/weak tier,
followed by matching evidence and a checklist. Unknown employment types, short or
missing descriptions, old postings and excluded roles remain available for manual
review rather than being described as suitable. Full-time metadata does not prove
an open-ended permanent contract. Verify requirements, work authorization, start
dates and whether the vacancy is still open before applying.

## Optional LinkedIn request controls

Add this top-level field to a profile to pace LinkedIn-only searches
(`"site_name": "linkedin"` or `"site_name": ["linkedin"]`). Keep other boards in
separate searches so a cooldown can skip LinkedIn independently. Mixed searches
and direct library calls retain their existing request behavior.

```json
{
  "linkedin_rate_control": {
    "minimum_request_interval_seconds": 5,
    "description_cache_hours": 24,
    "fallback_cooldown_seconds": 300,
    "consecutive_429_limit": 3,
    "search_timeout_seconds": 75
  }
}
```

All values are positive integers. Only the timeout override is optional. Allow time
for pacing when choosing worker and wrapper deadlines. Ten uncached details after
one search request add up to 50 seconds of pacing at the example interval.

On HTTP 429 the worker stops making LinkedIn requests without retrying. It can
still use cached details for remaining cards. The cooldown lasts for the longer
of the configured fallback and the server's `Retry-After` delay. Searches reached
during cooldown are skipped and reported as source errors. They aren't replayed.
Consecutive throttled searches trigger suspension for the rest of the run. A
completed search without a source error or 429 resets the streak.

Workers share `linkedin.sqlite3` under the profile output directory and rely on the
runner's exclusive lock. This file stores pacing and cooldown state and successful
details keyed by job ID, description format and country setting. Treat it as local
job data. Expired entries are removed on the next controlled search. Inspect
`linkedin_control` in the source reports for request counts, cache hits, skipped
details and the pause reason. The initial failed request is reported separately
in the source errors or warnings.

## Connect Linear

Set `linear.team_id` and `linear.state_id` to the target team and backlog status
UUIDs. `project_id`, `assignee_id` and `template_id` are optional; leave them empty
when they are not needed. `priority` defaults to 4 (Low). The example contains blank
IDs and will refuse to publish until its required destination is configured.

Create a personal API key through Linear's API settings and store it outside the
repository in a file accessible only to your user, for example
`~/.config/jobspy/linear.env` with mode 600 inside a mode-700 directory:

```text
LINEAR_API_KEY=<your personal API key>
```

Alternatively supply `LINEAR_API_KEY` through the process environment. The runner
parses the file as data, never shell-sources it, and does not print the credential.

```sh
# Collect, score, deduplicate and publish matching vacancies.
uv run --locked scripts/daily_job_search.py --config output/my-search/profile.json --run
```

Supplying `template_id` explicitly applies that template. The generated Markdown
replaces its description and includes Matching Score, Company, Date, Job Description
and Suggested Actions sections. Template defaults may apply other properties. The
runner confirms its requested status, project, assignee and template in the creation
response. It does not create or alter workspace templates automatically. If you also
use a manual form template, add an optional Matching Score field at the top to keep
its presentation consistent. Date is a tracking date; no job application is sent.

Linear reads include all pages of the configured team's issues, including archived
issues. Source/employer URLs and employer/title/city identity suppress duplicates.
Existing local records also suppress recreation after an issue is moved, canceled
or deleted. A UUIDv4 is journaled before each mutation and reused after an uncertain
response. Remote issue IDs reconcile mutations whose success response was lost.
The publisher stops on an API failure, retains pending candidates and does not
blindly retry mutations with new IDs. Changed titles or locations can still need
manual duplicate review.

Strong matches rank before weak matches. Up to `weak_match.max_issues_per_run` slots
are reserved within the overall cap, while retaining at least one strong candidate
when both tiers are available. With no weak candidates, strong matches can use the
whole cap. An overlapping run exits without starting another search.

## Schedule locally

Use the example wrapper with a profile path and an explicit mode. It resolves the
repository itself and uses `.venv/bin/python`; `JOBSPY_PYTHON` can override the
interpreter and `JOBSPY_RUN_TIMEOUT` can override its default four-hour deadline.
The wrapper does not install or change a crontab.

For example, after creating the log directory, add a line with your actual checkout
path to `crontab -e`:

```cron
0 9 * * * /bin/sh /absolute/path/JobSpy/scripts/run_scheduled_job_search.sh output/my-search/profile.json --run >> /absolute/path/JobSpy/output/my-search/cron.log 2>&1
```

Cron uses its host timezone; `profile.timezone` controls issue dates, not the trigger.
The computer and cron service must be running. Missed runs while the computer is off
are not replayed. Keep the sum of subprocess deadlines and delays below the wrapper
deadline, leaving time for Linear synchronization. Choose a request budget that is
appropriate for the sources; the runner does not circumvent rate limits.

Inspect `latest-summary.json` and the timestamped `runs/` directories for returned
rows, source errors/warnings, scores, strong/weak counts, created issue links and
publication failures. Keep `linear-ledger.json` and `pending-candidates.json` when
cleaning old reports. Logs and reports are retained until you remove them.

## Offline validation

```sh
# Score saved records without scraping or publishing.
uv run --locked scripts/daily_job_search.py --config output/my-search/profile.json \
  --input /path/to/saved-jobs.csv

uv run --locked --all-extras python -m unittest discover -s tests -v
```

The tests use a synthetic fixture and do not require personal profiles, CVs, API keys
or live network access. They cover false positives, strong/weak scores, publication
caps, duplicates and recovery after lost creation responses.
