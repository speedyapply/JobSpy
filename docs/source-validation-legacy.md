# Pre-upstream live validation (historical)

These observations belong to the old 1.1.82 implementation preserved on `finland`
at `2cc5a2d`. Adapter failures and APIs may have changed on main 1.5.0.

## Recorded live findings

In the 2026-12-24 validation, every native adapter was called separately for each
city, keyword **AI engineer**, five requested results, distance 0, no age filter,
and no proxies. These are historical observations, not availability guarantees.

| Source | Helsinki / Espoo | Finding |
|---|---|---|
| LinkedIn | 5 / 5 | HTTP 200, requested city labels. |
| Indeed | 5 / 5 | HTTP 200 GraphQL, requested city labels; keyword relevance can be broad. |
| Jobylon | 1 / 0 | HTTP 200; one WithSecure Helsinki role. Nine matching-slug pages inspected per city; Espoo empty without budget exhaustion. |
| Google | 0 / 0 | HTTP 200, initial cursor absent; empty result vs parser incompatibility unverified. |
| Glassdoor | no request | Country model rejects Finland for Glassdoor. |
| ZipRecruiter | no listings | HTTP 403; adapter targets US/Canada. |
| Bayt | no listings | HTTP 403 challenge; adapter ignores location. |
| Naukri | no listings | HTTP 406, reCAPTCHA required; India-focused adapter. |
| BDJobs | no request | Core passes `user_agent`, constructor rejects it; adapter also ignores location and targets Bangladesh. |

All 21 returned rows passed the requested city-label check. Counts are bounded
samples and may overlap across sources. The six other regional portals in the
profile are discovery links only, not native adapters. Earlier raw evidence is under
`output/finland/source-check/` when retained locally; active-profile diagnostics use
the configured `testing.output_subdirectory`.

After the config refactor, the eight enabled source/location combinations were
tested again with the same keyword. Counts and statuses were unchanged: 21 rows,
all matching the configured city; Jobylon Espoo empty, Google parsing unverified.
No masked source was called. The final offline suite passed 22 tests; dependency
compatibility, runtime smoke checks and source/wheel builds also passed.

