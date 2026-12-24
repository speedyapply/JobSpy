# Configurable search profiles

For recurring searches with configurable matching and optional Linear tracking, see
[scheduled searches](scheduled-searches.md).

Use uv for setup and execution:

```sh
uv sync --locked --all-extras
uv pip check
uv run --locked scripts/check_environment.py
uv run --locked python -m unittest discover -s tests -v
```

Both helpers require `--config`; no region, city, keyword or regional output path
is embedded in the helper code. Copy `config/finland.json` to configure another
market. The library's direct Python API remains available without a profile.

```sh
uv run --locked scripts/search_jobs.py --config config/finland.json
uv run --locked scripts/search_jobs.py --config config/finland.json --run
uv run --locked scripts/check_sources.py --config config/finland.json --preview
uv run --locked scripts/check_sources.py --config config/finland.json
```

The search helper previews settings by default, without network requests. `--run`
fetches jobs and writes `jobs.csv`, `search-report.json` and `discovery-links.json`
to the configured output directory. Duplicate source/job URLs are removed.
The search report preserves main's per-location source errors/warnings.

## Profile fields

| Field | Purpose |
|---|---|
| `scrape` | Arguments for `scrape_jobs()`: sources, keyword, Indeed country, limits, description settings, etc. |
| `locations` | Separate searches, each with a `query` and optional exact `city` label filter. |
| `disabled_sources` | Sources excluded from both the search helper and diagnostic tests. |
| `google_search_template` | Google Jobs query template, with `{search_term}` and `{location}` placeholders. |
| `discovery_domains` | Optional domains used to generate browser search links per location. These are not scraped. |
| `testing` | Diagnostic limits, `workers`, `timeout_seconds`, and `output_subdirectory`. |
| `output_directory` | Output root; relative paths resolve from the repository root. Runs overwrite their output files. |

Source exclusions take precedence over `scrape.site_name`. They are also passed to
the library as `exclude_sites`, so excluded scrapers are never instantiated. Existing
source adapters remain installed for compatibility. Direct API callers can use
`exclude_sites` themselves; calls without a profile retain the existing default of
all sources except Google. Google remains enabled in the example profile; on main
1.5.0 it reported `no job data returned` despite HTTP 200. See `AGENTS.md`.

Set `locations[].city` to enforce an exact published city label after each source
search. Unknown locations and nearby-city labels are excluded from `jobs.csv`;
diagnostics preserve both raw and filtered CSVs. This checks labels, not actual work
arrangements. Omit `city` for country-wide searches. `distance` controls source search
radius where supported. `country_indeed` applies to Indeed/Glassdoor/SEEK; Jobylon uses
the explicit location query. Job search relevance varies by source.

The diagnostic helper runs one bounded subprocess per source/location, recording
HTTP statuses, logs, exceptions and returned samples in JSON plus a Markdown report.
It distinguishes successful listings, completed empty Jobylon searches, unverified
empty pages, request failures and timeouts. HTTP 200 alone does not establish that
scraping works. No posting-age restriction is applied by the example test settings.

## Native Jobylon adapter

Select `site_name="jobylon"` in the Python API. The adapter discovers public vacancy
URLs from `https://emp.jobylon.com/sitemap-jobs.xml` and parses `JobPosting` JSON-LD.
No additional dependency, browser or employer API credential is required.

- All keyword words must match title/company URL slug words. This is case/accent
  insensitive; Boolean operators and full-description search are unavailable.
- Standard country names use the shared `Country` model. Localized names and code aliases
  come from `scrape.jobylon_location_aliases` in the profile. No target country is
  inferred from description text. Multi-location jobs use the first matching address.
- Supports age, remote-only and job-type filters where published, description
  formats, offsets and result limits. Unknown filtered fields are excluded; hybrid
  is not remote. Radius filtering is unavailable; `easy_apply=True` records a source error.
- `jobylon_max_pages` bounds detail requests, in addition to one sitemap request.
  A warning indicates exhausted budget. Sitemap order is preserved and `lastmod`
  is not treated as publication date. Offset applies after filters.
- Missing pages, employer/login redirects, absent structured postings and explicitly
  expired postings are skipped. HTTP errors use `self.fail()` and appear in
  `jobs.attrs["errors"]`. Other freshness depends on the public sitemap.

Source research and regional examples are in [Finland notes](finland.md). Recorded
live findings, implementation layout and guidance for future agents are in
[AGENTS.md](../AGENTS.md).

The upstream CLI and optional MCP server also support Jobylon. The CLI accepts
`--site jobylon` and `--jobylon-max-pages`; localized aliases are available through
the Python API, MCP and JSON profiles. See [upstream integration](upstream-integration.md).
