# Building and maintaining source adapters

## Workflow

1. Read the current README, package metadata, `scrape_jobs()` orchestration, shared
   models, session helpers, and a working adapter before adding anything. Recheck
   these contracts after upstream changes; do not copy old core files over main.
2. Inspect public search pages, robots/sitemaps, and public vacancy source. Identify
   the discovery mechanism, pagination, structured data and actual field shapes.
   Browser inspection is useful when HTML alone does not explain the behavior.
   Distinguish public sources from employer APIs that require configured credentials.
3. Implement a source-local class matching the current no-argument `Scraper` constructor and
   `scrape(ScraperInput) -> list[JobPost]` contract. Use shared sessions, logging and
   models rather than adding a second network stack or aggregation path.
4. Register the source enum, adapter mapping/import, and any source-specific input
   parameters. Use self.fail/self.warn and preserve DataFrame.attrs diagnostics. Preserve existing defaults and upstream normalization. Region, query,
   aliases and active/excluded sources belong in configuration or caller arguments.
5. Normalize only published facts into `JobPost`. Keep unknown fields unknown.
   Distinguish missing listings, parsing failures, transport errors and rate limits.
   Bound network requests, set timeouts, respect pagination and deduplicate stable IDs.
6. Add offline parser/network tests and a public `scrape_jobs()` integration test.
   Test actual upstream contracts, missing fields, location leakage, filters, offsets,
   exhausted budgets, malformed payloads and blocked responses.
7. Verify imports, dependency compatibility and package builds using the project's
   current environment manager. Then perform a small live test. Record HTTP evidence,
   exact parameters, returned locations and limitations; HTTP 200 is not sufficient.

## Jobylon investigation and design

The general `https://emp.jobylon.com/jobs/` page redirected to employer login.
The public robots file linked `sitemap.xml`, which linked `sitemap-jobs.xml`.
The latter exposed public vacancy URLs without requiring a feed credential.
Jobylon's documented Feed API is employer-configured, so it was not used as a
global search endpoint. Public vacancy HTML already contained schema.org
`JobPosting` JSON-LD; browser automation and a new dependency were unnecessary.

The adapter reads the jobs sitemap once, matches all query words against URL slug
words, deduplicates numeric job IDs, and sequentially fetches candidate vacancies.
`jobylon_max_pages` bounds detail requests. JSON-LD supports an object, an array,
or an `@graph`; unrelated and malformed script blocks are skipped.

Observed addresses often omitted `addressCountry` but included a localized country
name at the end of `streetAddress`. The final implementation uses shared country
names/codes and caller-configured aliases. It checks all published addresses and
returns the first matching location. It never uses incidental country mentions in
the description to decide work location.

The parser extracts title, employer, description, publication date, location and
public application URL. Formats use shared converters. Age, job type and remote
filters reject unknown fields when requested. A sitemap `lastmod` is not a posting
date. Missing pages, login/employer redirects, absent JSON-LD and explicitly expired
postings are skipped. HTTP errors are recorded with self.fail() in the current upstream contract;
the original implementation raised a source exception.

Limitations: slug-word search is narrower than description/semantic search; no
Boolean query syntax or radius filtering; redirected external career pages are
not parsed; coverage/freshness depend on the public sitemap. An exhausted page
budget must not be reported as a complete market scan.

## Integration points in the original implementation (saved at 2cc5a2d)

- `jobspy/jobylon/__init__.py`: adapter, discovery, parsing and filtering.
- `jobspy/model.py`: `Site.JOBYLON` and optional source input settings.
- `jobspy/__init__.py`: mapping/import and forwarding of settings.
- `jobspy/exception.py`: source-specific request error.
- `tests/test_jobylon.py`: offline regression tests and DataFrame integration.
- `config/finland.json`, `scripts/profile_config.py`: example profile and generic
  settings/source exclusions. These are convenience tooling, not adapter requirements.
- `scripts/check_sources.py`: bounded live diagnostics with HTTP and parser evidence.

See `AGENTS.md` for the historical live results and `docs/profiles.md` for usage.
The pre-upstream work used uv, Python 3.10, 22 passing offline tests and passing
source/wheel builds. These results must be revalidated against the new main base.

## Reintegrating after upstream updates

Preserve the complete old branch before switching. Update main with a fast-forward
pull, inspect its changed interfaces and dependencies, and create a fresh integration
branch from that main. Port the adapter and tests first. Apply minimal changes to
the new source registry and shared models; do not restore obsolete package metadata,
lockfiles, README sections or workflow definitions from the old branch wholesale.
Adapt convenience profiles/helpers to new APIs separately. Keep the updated main
commit in the integration branch's ancestry and record what upstream now provides.

References:

- [Public jobs sitemap](https://emp.jobylon.com/sitemap-jobs.xml)
- [Feed API](https://developer.jobylon.com/feed-api/)
- [Employer job URL redirects](https://developer.jobylon.com/job-url-redirect?docId=5CeMuSXUZT83cXrpZDgS1)

The current port follows main 1.5.0; see [upstream assessment](upstream-integration.md)
for changed contracts, typed source models, CLI/MCP registration and validation.
