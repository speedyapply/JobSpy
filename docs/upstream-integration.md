# Main 1.5.0 assessment and Jobylon port

## Preserved effort and updated base

The original branch was saved as `finland` commit **2cc5a2d**, including the extension
workflow in `docs/adding-sources.md`, implementation, profiles, uv setup and 22 tests.
Then `main` was fast-forwarded from **6e014cf** to **118142f** with
`git pull --ff-only origin main`. The new `jobylon-integration` branch starts at
that exact main commit. The old branch is not merged over the new implementation.

## What main now provides

The package is version 1.5.0, with standardized `[project]` metadata, CLI/MCP entry
points, optional MCP dependencies and source-specific typed models. HelloWork and
SEEK/JobStreet/Jobsdb have been added. Ruff and strict mypy replace the previous
formatting/development setup. CI checks Python 3.10 through 3.14 and builds both
the library and the MCP distribution. Release publishing now follows release events.

The Python API still returns a pandas DataFrame. The CLI supports JSON Lines and
CSV/JSON/JSONL output, field selection and exit codes. MCP returns search previews,
stored details and explicit per-source errors/warnings. Shared `records.py` handles
output. CLI/MCP default to four boards; the Python API defaults to all except Google.

Core changes that affect extension code:

| Earlier branch | Main 1.5.0 contract |
|---|---|
| Local source mapping inside scrape_jobs | Module-level `SCRAPER_MAPPING` |
| Constructor accepts proxies/CA/user agent | No-argument constructor; settings live in ScraperInput |
| `scrape() -> JobResponse` | `scrape() -> list[JobPost]` |
| `site_type`, `country` | `site_name`, `country_indeed` |
| `company_name`, nested pay normalization | `company`, flat JobPost salary fields and model serializer |
| Tuple Country values / helper conversion | String-valued Country enum and `Country(value)` |
| tls-client | curl_cffi TLS sessions; requests sessions remain available |
| `create_session(proxies=...)` | `create_session(session, scraper_input)` |
| Separate description converters | `description_fields()` populates description and emails |
| Source exceptions / silent empty frames | `self.fail()`, `self.warn()`, DataFrame.attrs diagnostics |
| LinkedIn-only detail toggle | Shared `fetch_description`; old alias deprecated |

## Porting decisions

- Reimplemented Jobylon against those interfaces with typed source response models.
  The discovery/filtering behavior and request budget are retained, but upstream
  settings, normalization, sessions and failure reporting are used directly.
- Registered Jobylon in the shared mapping and enum, CLI help and MCP board schema.
  Python/MCP expose the detail budget and address aliases; CLI exposes the budget.
- Retained the configurable exclusion API and region-independent helpers. Helpers
  now observe requests/curl_cffi and preserve upstream source diagnostic attrs.
- Retained main's pyproject, dependencies, poetry.lock and workflows. Added a uv.lock
  generated from the current metadata for the user's local uv workflow; no old
  runtime/development requirements or lockfile are transplanted.
- Kept new main adapters available and unchanged. Historical regional source masks
  remain profile data; their older test failures do not establish current behavior.
- Ported offline tests to list results, central validation and DataFrame metadata;
  added checks for CLI/MCP integration and the new diagnostic/error contracts.

## Validation

The port passed 28 offline tests, Ruff lint/format checks, full strict mypy on 41
source files, dependency compatibility and runtime smoke checks, and builds of both
the library and MCP distributions. Tests include CLI selection/exit codes, MCP
previews/details, centralized argument validation and source error metadata.

A fresh live profile check made eight source/location calls on this base:

| Source | Helsinki / Espoo | Main 1.5.0 finding |
|---|---|---|
| LinkedIn | 5 / 5 | Successful, exact city labels. |
| Indeed | 5 / 5 | Successful, exact city labels. |
| Jobylon | 1 / 0 | One WithSecure Helsinki job; clean empty Espoo scan. Sitemap plus nine candidate pages per city, no exhausted budget. |
| Google | 0 / 0 | HTTP 200 but `attrs['errors']['google']` reports `no job data returned`. This is a scraper failure, not proof of no vacancies. |

All 21 returned rows matched the configured city label; none of the five masked
sources was called. The live JSON/Markdown report and raw/filtered CSVs are under
`output/finland/source-check-active/`. Historical failures of masked adapters have
not been retested on this base and are not claimed to persist.

Both wheels also installed into an isolated temporary environment. Imports outside
the checkout, the Jobylon registry/API serialization, CLI help/version and MCP board
schema passed there. MCP preview/detail calls passed in the offline suite.

One upstream smoke-test limitation remains: `mcp-jobspy < /dev/null` did not exit
within a bounded 10-second check in this environment. The same timeout reproduced
with the unmodified main MCP server code and with the ported wheel, so the upstream
transport behavior was retained rather than changed as part of this adapter port.
This is separate from the passing MCP schema/tool tests and package builds.

Run the checks in AGENTS.md. Live results are transient and generated artifacts are
ignored. Review the current diff against `118142f`, not the entire old regional
branch diff. Upstream metadata, poetry.lock and workflows remain unchanged.
