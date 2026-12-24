# Finland profile and research

The editable example is `config/finland.json`. It targets **AI engineer** roles in
**Helsinki and Espoo**, with exact city-label filtering. Enabled sources are LinkedIn,
Indeed, Jobylon and Google. Glassdoor, ZipRecruiter, Bayt, Naukri and BDJobs are masked
in configuration, based on the recorded validation in [AGENTS.md](../AGENTS.md).
Google remains available but its job parsing was unverified in the live test.

Use the region-independent helpers:

```sh
uv run --locked scripts/search_jobs.py --config config/finland.json
uv run --locked scripts/search_jobs.py --config config/finland.json --run
uv run --locked scripts/check_sources.py --config config/finland.json --preview
uv run --locked scripts/check_sources.py --config config/finland.json
```

Copy this profile to search another market. Change `locations`, `scrape.search_term`,
`scrape.country_indeed`, source selection/masks and discovery domains as needed.
Jobylon localized address aliases (such as Suomi to Finland) are configured in
`scrape.jobylon_location_aliases`; standard country names use the shared model; code aliases belong in the profile.
No target region is embedded in the helper or Jobylon adapter logic.

The example output directory is `output/finland`. The search writes `jobs.csv` and
`discovery-links.json`; active diagnostics write under `source-check-active`.
Files are overwritten on repeated runs. See [profile documentation](profiles.md)
for the complete schema, test commands, compatibility and scraper limitations.

Duunitori, Jobly, Job Market Finland, Work in Finland, Kuntarekry and Valtiolle
remain discovery-only links. Browser search indexing and freshness are not guaranteed.
Jobylon now has a native adapter; it skips employer-hosted redirects.

## Research sources

- [Metropolia: finding work in Finland](https://www.metropolia.fi/en/services/services-to-highly-educated-immigrants/finding-work-in-finland) — LinkedIn and Finnish job portals.
- [City of Helsinki: job search tips](https://www.hel.fi/en/business-and-work/jobseekers/start-your-job-search/job-search-tips) — Job Market Finland and Duunitori.
- [TEK: where to look for a tech job](https://www.tek.fi/en/services-and-benefits/job-search-and-career/tools-and-information-for-job-seekers/where-to-look-for-a-tech-job-in-finland) — Jobly and LinkedIn.
- [Suomi.fi: finding work](https://www.suomi.fi/guides/work-in-finland/before-finland/look-for-work) — national employment services and Valtiolle.
- [Uusimaa employment services](https://tyollisyys.palvelumanuaali.fi/en/services/i-wish-to-find-a-job) — Kuntarekry and LinkedIn.
- [EURES: Finland](https://eures.europa.eu/living-and-working/living-and-working-conditions-europe/living-and-working-conditions-finland_en) — Work in Finland for English-language opportunities.
- [Jobylon: public job URL redirects](https://developer.jobylon.com/job-url-redirect?docId=5CeMuSXUZT83cXrpZDgS1) — public vacancy URL structure and employer redirects.
- [Public Jobylon jobs sitemap](https://emp.jobylon.com/sitemap-jobs.xml) — native vacancy discovery.
