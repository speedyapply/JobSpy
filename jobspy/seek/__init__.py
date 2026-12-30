from __future__ import annotations

import math

from curl_cffi.requests import Response

from jobspy.model import (
    Compensation,
    Country,
    JobPost,
    Location,
    Scraper,
    ScraperInput,
)
from jobspy.seek.constant import (
    details_query,
    job_type_codes,
    job_type_labels,
    jobs_per_page,
    km_per_mile,
    markets,
    max_distance_km,
    pay_intervals,
    private_advertiser,
    rate_limited,
    remote_arrangement,
    salary_pattern,
    search_query,
    thousands_separator,
)
from jobspy.seek.model import Job, JobDetails, JobSearch, Market
from jobspy.util import (
    TLSRotating,
    check_status,
    create_session,
    description_fields,
    too_old,
)


class Seek(Scraper):
    graphql_url = "https://au.seek.com/graphql"

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        self.scraper_input = scraper_input
        self.country = scraper_input.country_indeed
        if self.country not in markets:
            self.warn(
                f"country_indeed {self.country.value} isn't supported, skipping it"
            )
            return []
        self.market = markets[self.country]
        self.session = create_session(TLSRotating(scraper_input.proxies), scraper_input)
        params = self._search_params()
        job_list: list[JobPost] = []
        seen: set[object] = set()
        first_page = page = scraper_input.offset // jobs_per_page + 1
        skip = scraper_input.offset % jobs_per_page

        while len(job_list) < scraper_input.results_wanted:
            self.log.info(f"search page: {page}")
            try:
                response = self._graph(
                    search_query, {"params": params | {"page": page}}
                )
                check_status(response)
                answer = response.json()
                result = (answer.get("data") or {}).get("jobSearchV6")
                if not result:
                    raise ValueError(f"API error: {answer.get('errors')}")
                search = JobSearch.model_validate(result)
                last_page = math.ceil(search.totalCount / jobs_per_page)
                jobs = search.data
                new_jobs = []
                for job in jobs:
                    job_id = job.get("id")
                    if job_id not in seen:
                        seen.add(job_id)
                        new_jobs.append(job)
            except Exception as e:
                self.fail(str(e))
                break
            place = scraper_input.location
            if page == 1 and place and not search.location:
                self.warn(f"location '{place}' not found")

            found = len(job_list)
            stale = False
            for job in new_jobs[skip if page == first_page else 0 :]:
                try:
                    job_post = self._process_job(job)
                except Exception as e:
                    self.log.warning(f"skipping job: {e}")
                    continue
                if not job_post:
                    stale = True
                    continue
                job_list.append(job_post)
                if len(job_list) >= scraper_input.results_wanted:
                    break

            if not new_jobs or (stale and len(job_list) == found) or page >= last_page:
                break
            page += 1

        return job_list

    def _graph(self, query: str, variables: dict[str, object]) -> Response:
        return self.session.post(
            self.graphql_url, json={"query": query, "variables": variables}
        )

    def _search_params(self) -> dict[str, str | int]:
        params: dict[str, str | int | None] = {
            "siteKey": self.market.site_key,
            "locale": "en-AU",
            "pageSize": jobs_per_page,
            "keywords": self.scraper_input.search_term,
            "where": self.scraper_input.location,
        }
        distance = self.scraper_input.distance
        if self.scraper_input.location and distance is not None:
            params["distance"] = min(round(distance * km_per_mile), max_distance_km)
        if hours_old := self.scraper_input.hours_old:
            params["dateRange"] = max(2, math.ceil(hours_old / 24))
            params["sortMode"] = "ListedDate"
        job_type = self.scraper_input.job_type
        if job_type in job_type_codes:
            params["workType"] = job_type_codes[job_type]
        elif job_type:
            self.warn(f"job_type {job_type.value} isn't supported, ignoring it")
        if self.scraper_input.is_remote:
            params["workArrangement"] = remote_arrangement
        if self.scraper_input.easy_apply:
            self.warn("easy_apply isn't supported, ignoring it")
        return {name: value for name, value in params.items() if value is not None}

    def _process_job(self, raw: dict[str, object]) -> JobPost | None:
        job = Job.model_validate(raw)
        if too_old(job.listingDate.timestamp(), self.scraper_input.hours_old):
            return None
        job_types = [
            job_type
            for label in job.workTypes
            for job_type in job_type_labels.get(label, [])
        ]
        company = job.companyName or job.advertiser
        fetch = self.scraper_input.fetch_description
        details = self._fetch_details(job.id) if fetch else {}
        return JobPost(
            id=f"seek-{job.id}",
            title=job.title,
            company=None if company == private_advertiser else company,
            company_url=job.companyUrl,
            company_logo=job.serpLogoUrl,
            location=self._parse_location(job.location, self.country),
            job_url=f"https://{self.market.domain}/job/{job.id}",
            date_posted=job.listingDate.date(),
            job_type=job_types or None,
            is_remote=any(a.id == remote_arrangement for a in job.arrangements),
            **self._parse_salary(job, self.market).model_dump(),
            listing_type=job.jobAdType.lower() if job.jobAdType else None,
            job_function=job.classification,
        ).model_copy(update=details)

    @staticmethod
    def _parse_location(label: str | None, country: Country) -> Location:
        """label is "Suburb, Area", an area alone ("Sydney NSW") or the country."""
        if not label or label.lower() == country.value:
            return Location(country=country)
        city, comma, state = label.partition(", ")
        if not comma:
            return Location(state=label, country=country)
        return Location(city=city, state=state, country=country)

    @staticmethod
    def _parse_salary(job: Job, market: Market) -> Compensation:
        match = salary_pattern.fullmatch(job.salaryLabel or "")
        if not match:
            return Compensation()
        symbols = (market.currency_symbol, market.currency)
        if not job.currencyLabel and match["symbol"].strip() not in symbols:
            return Compensation()
        low, high = (
            float(
                thousands_separator.sub("", amount).replace(",", ".").replace("k", "e3")
            )
            for amount in (match["low"], match["high"] or match["low"])
        )
        return Compensation(
            interval=pay_intervals[match["unit"]],
            min_amount=low,
            max_amount=high,
            currency=job.currencyLabel or market.currency,
        )

    def _fetch_details(self, job_id: str) -> dict[str, object]:
        try:
            response = self._graph(
                details_query, {"id": job_id, "zone": self.market.zone}
            )
            check_status(response)
            answer = response.json()
            errors = answer.get("errors") or []
            codes = [(error.get("extensions") or {}).get("code") for error in errors]
            warning = "job details rate limited: use proxies"
            if rate_limited in codes:
                if warning not in self.warnings:
                    self.warn(warning)
            elif errors:
                self.warn(f"job {job_id}: {errors[0].get('message')}")
            job = JobDetails.model_validate(
                (answer.get("data") or {}).get("jobDetails") or {}
            )
            return {
                **description_fields(
                    job.content, self.scraper_input.description_format
                ),
                "company_industry": job.industry,
                "company_url_direct": job.website,
                "company_addresses": job.primaryLocation,
                "company_num_employees": job.size,
                "company_description": job.description,
                "company_rating": job.rating,
                "company_reviews_count": job.reviews,
            }
        except Exception as e:
            self.warn(f"job {job_id}: {e}")
            return {}
