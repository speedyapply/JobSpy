# Project guide for agents

## Current base and preserved work

This integration branch is based on main **118142f**, JobSpy **1.5.0**. Original
regional configuration and Jobylon work is preserved on `finland` at **2cc5a2d**.
Read `docs/adding-sources.md` for the extension workflow and
`docs/upstream-integration.md` for the assessment and porting decisions. Historical
source-test findings are in `docs/source-validation-legacy.md`; do not assume those
failures still apply to rewritten upstream adapters.

## Architecture

JobSpy is a Python 3.10+ library with a DataFrame API, a `jobspy` CLI, and an optional
MCP server. The upstream implementation includes HelloWork and SEEK in addition
to the earlier sources; this branch adds native Jobylon.

- `jobspy/__init__.py`: module-level `SCRAPER_MAPPING`, validated input and concurrent
  orchestration, then DataFrame serialization and `attrs` error/warning metadata.
- `jobspy/model.py`: Pydantic models, source enums, centralized validation and flat
  JobPost fields. `company` replaces the old `company_name`. `Country.value` is a string.
- `jobspy/util.py`: shared `RequestsRotating` / curl_cffi `TLSRotating` sessions,
  timeout/proxy handling, `create_session(session, input)` and `description_fields()`.
- `jobspy/<source>/`: adapters and optional typed source response models.
- `jobspy/cli.py`, `records.py`, `mcp.py`: upstream CLI, shared output helpers and MCP.
- `jobspy/jobylon/`: public sitemap discovery and typed JSON-LD parsing.

An adapter has a no-argument constructor, calls `super().__init__()`, and implements
`scrape(ScraperInput) -> list[JobPost]`. Use `self.fail()` / `self.warn()`; the public
DataFrame exposes `attrs['errors']` and `attrs['warnings']`. Do not reintroduce the old
JobResponse wrapper, constructor request settings, source exception flow, tuple-based
Country values, tls-client, or old serialization logic.

## Environment and checks

Upstream pyproject metadata, dependencies, poetry.lock, Ruff/mypy tooling and workflows
are retained. uv.lock is regenerated against this base for local uv use; the old lock
is not restored. Python 3.10 is selected by `.python-version`. `.venv` is ignored.

```sh
uv sync --locked --all-extras
uv pip check
uv run --locked --all-extras scripts/check_environment.py
uv run --locked --all-extras python -m unittest discover -s tests -v
uv run --locked --all-extras ruff check jobspy scripts tests
uv run --locked --all-extras ruff format --check jobspy scripts tests
uv run --locked --all-extras mypy
uv build
uv run --locked jobspy --help
```

The MCP extra is optional for normal library use. Use `--all-extras` when checking
MCP integration tests; `uv sync --locked` suffices for runtime plus upstream dev tools.
Do not replace upstream Ruff/mypy with the old Black/Jupyter dependency set.

## Profiles and live checks

Regional data belongs in JSON profiles, not adapter/helper control flow. Helpers
require `--config`. The example `config/finland.json` targets AI engineer in Helsinki
and Espoo; it masks Glassdoor, ZipRecruiter, Bayt, Naukri and BDJobs and selects
LinkedIn, Indeed, Jobylon and Google. Masks preserve the other adapters and override
explicit source selection. Direct API defaults retain upstream behavior: all sources
except Google. New main regional adapters are available but not automatically added
to this regional profile.

```sh
uv run --locked scripts/search_jobs.py --config config/finland.json
uv run --locked scripts/search_jobs.py --config config/finland.json --run
uv run --locked scripts/check_sources.py --config config/finland.json --preview
uv run --locked scripts/check_sources.py --config config/finland.json
```

Preview commands make no network requests. Live diagnostics use subprocess deadlines,
HTTP summaries, source attrs and logs to distinguish jobs, empty responses, failures
and unknown parser outcomes. A DNS restriction is not a site failure; HTTP 200 alone
is not proof of working scraping. Raw and exact-city-label CSVs are saved separately.
Counts may overlap between sources. A remote role may carry a city label. Outputs
are ignored and overwritten on repeated runs. See `docs/profiles.md` for details.

The new-base check returned 5/5 LinkedIn, 5/5 Indeed and 1/0 Jobylon rows for the
configured cities; all 21 rows matched city labels. Google now explicitly records
`no job data returned` in its error attrs despite HTTP 200. No masked adapter was
called. The port passed 28 offline tests, Ruff, full strict mypy, environment checks,
and library/MCP builds; see `docs/upstream-integration.md` for the detailed record.
Isolated wheel import/API/CLI checks also passed. The MCP stdin-EOF exit smoke test
timed out on both unmodified main server code and the ported wheel in this environment;
do not describe that transport lifecycle check as passed. MCP tool/schema tests passed.

## Jobylon-specific limits

The adapter uses the public jobs sitemap and JobPosting JSON-LD, with no new runtime
dependency or API key. Query words match title/company URL slugs. Locations come from
published addresses; localized country names and country codes can be supplied in
`jobylon_location_aliases`. Do not infer the work country from description mentions.
Jobylon always reads details because location filtering requires them, so descriptions
are available even without `fetch_description`.

`jobylon_max_pages` bounds detail requests and warns when exhausted. Unknown values
are excluded by requested age/job-type/remote filters. Hybrid is not remote. Radius
filtering is unavailable. External/login redirects, 404 pages, absent JSON-LD and
explicitly expired postings are skipped. HTTP failures are recorded through the
upstream error contract. No custom JobylonException is introduced.

## Working tree

Keep generated diagnostics, .venv, mypy caches and build outputs out of commits.
The original effort is committed on `finland`; this new integration is prepared on
`jobylon-integration` for review. Preserve main's base rather than cherry-picking the
old branch's core files or package/workflow changes wholesale.
