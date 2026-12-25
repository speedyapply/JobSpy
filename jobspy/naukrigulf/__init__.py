from __future__ import annotations

import math
import random
import re
import time

from jobspy.model import (
    Compensation,
    CompensationInterval,
    Country,
    JobPost,
    Location,
    Scraper,
    ScraperInput,
)
from jobspy.naukrigulf.constant import (
    headers,
    job_type_labels,
    jobs_per_page,
    place_levels,
    place_params,
)
from jobspy.naukrigulf.model import (
    Experience,
    Job,
    JobDetails,
    JobSearch,
    Places,
)
from jobspy.util import (
    TLSRotating,
    check_status,
    create_session,
    description_fields,
    extract_emails_from_text,
    plain_converter,
    too_old,
    utc_date,
)


class NaukriGulf(Scraper):
    """Scraper for NaukriGulf job listings."""

    base_url = "https://www.naukrigulf.com"
    search_url = f"{base_url}/spapi/jobapi/search"
    job_page_url = f"{base_url}/spapi/jobs"
    places_url = "https://suggest.naukrigulf.com/suggest/ngCommonSuggester"
    delay = (2, 5)

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        self.scraper_input = scraper_input
        self.session = create_session(TLSRotating(scraper_input.proxies), scraper_input)
        if scraper_input.is_remote:
            self.warn("is_remote isn't supported, ignoring it")
        if scraper_input.job_type:
            self.warn(
                f"job_type {scraper_input.job_type.value} isn't supported, ignoring it"
            )
        params = self._search_params()
        job_list: list[JobPost] = []
        seen: set[object] = set()
        first_page = page = scraper_input.offset // jobs_per_page + 1
        skip = scraper_input.offset % jobs_per_page

        while len(job_list) < scraper_input.results_wanted:
            if page > first_page:
                time.sleep(random.uniform(*self.delay))
            self.log.info(f"search page: {page}")
            try:
                page_params: dict[str, str | int] = params | {
                    "Offset": (page - 1) * jobs_per_page,
                    "pageNo": page,
                }
                if page > 1:
                    page_params["isPagination"] = "true"
                response = self.session.get(
                    self.search_url, params=page_params, headers=headers
                )
                check_status(response)
                result = JobSearch.model_validate(response.json())
                jobs = result.jobs or []
                last_page = math.ceil(result.totalJobsCount / jobs_per_page)
                new_jobs = [job for job in jobs if job.get("jobId") not in seen]
                seen.update(job.get("jobId") for job in jobs)
            except Exception as e:
                self.fail(str(e))
                break

            fresh = False
            for raw in new_jobs[skip if page == first_page else 0 :]:
                try:
                    job = Job.model_validate(raw)
                    if job.latestPostedDate and too_old(
                        job.latestPostedDate, scraper_input.hours_old
                    ):
                        continue
                    fresh = True
                    job_post = self._process_job(job)
                except Exception as e:
                    self.log.warning(f"skipping job: {e}")
                    continue
                if job_post:
                    job_list.append(job_post)
                    if len(job_list) >= scraper_input.results_wanted:
                        break

            if not new_jobs or not fresh or page >= last_page:
                break
            page += 1

        return job_list

    def _search_params(self) -> dict[str, str | int]:
        params: dict[str, str | int] = {
            "Keywords": self.scraper_input.search_term or "",
            "Limit": jobs_per_page,
        }
        if location := self._location():
            params["Location"] = location
        if hours_old := self.scraper_input.hours_old:
            params |= {
                "Freshness": math.ceil(hours_old / 24),
                "SortPreference": "date",
            }
        if self.scraper_input.easy_apply:
            params["isEasyApply"] = "true"
        return params

    def _location(self) -> str | None:
        location = self.scraper_input.location
        parts = [part.strip() for part in (location or "").split(",")]
        places = list(dict.fromkeys(filter(None, parts)))
        if len(places) < 2:
            return location
        try:
            levels = {place: self._place_level(place) for place in places}
        except Exception as e:
            self.warn(f"location '{location}' not looked up, searching each place: {e}")
            return location
        narrowest = max((n for n in levels.values() if n is not None), default=None)
        return ", ".join(p for p in places if levels[p] in (None, narrowest))

    def _place_level(self, place: str) -> int | None:
        response = self.session.get(
            self.places_url, params=place_params | {"astext": place}
        )
        check_status(response)
        pattern = re.compile(rf"\b{re.escape(place)}\b", re.IGNORECASE)
        return max(
            (
                place_levels[match.type]
                for match in Places.model_validate(response.json()).title
                if match.type in place_levels
                and any(pattern.search(name) for name in match.name)
            ),
            default=None,
        )

    def _process_job(self, job: Job) -> JobPost | None:
        if self.scraper_input.easy_apply and not job.isEasyApply:
            return None

        fields = description_fields(
            job.description, self.scraper_input.description_format
        )
        emails = self._merge_emails(fields.get("emails"), job.email)
        if emails:
            fields["emails"] = emails

        company_name = (
            None
            if job.isConfidentialCompany
            else (job.company.name or "").strip() or None
        )
        company_url = (
            f"{self.base_url}/{job.company.url.lstrip('/')}"
            if job.company.url and not job.isConfidentialCompany
            else None
        )
        job_post = JobPost(
            id=f"ng-{job.jobId}",
            title=job.designation,
            company=company_name,
            company_url=company_url,
            company_logo=job.logoUrl or job.tELogoUrl or None,
            location=self._parse_location(job.location),
            job_url=f"{self.base_url}/{job.jdURL.lstrip('/')}",
            date_posted=utc_date(job.latestPostedDate),
            skills=(
                [s.strip() for s in job.keywords.split(",") if s.strip()]
                if job.keywords
                else None
            ),
            experience_range=self._format_experience(job.experience),
            vacancy_count=job.vacancies or None,
        ).model_copy(update=fields)

        if self.scraper_input.fetch_description:
            details = self._fetch_details(job.jobId, job_post.emails)
            job_post = job_post.model_copy(update=details)
        return job_post

    @staticmethod
    def _merge_emails(existing: object, extra_text: str | None) -> list[str] | None:
        extra = extract_emails_from_text(extra_text) or []
        base = existing if isinstance(existing, list) else []
        merged = list(dict.fromkeys([*base, *extra]))
        return merged or None

    @staticmethod
    def _format_experience(exp: Experience | None) -> str | None:
        if not exp:
            return None
        low, high = (exp.min or "").strip(), (exp.max or "").strip()
        if low and high:
            return f"{low}-{high} years"
        if low:
            return f"{low}+ years"
        if high:
            return f"0-{high} years"
        return None

    @classmethod
    def _parse_location(cls, text: str | None) -> Location | None:
        if not text:
            return None
        city_part, sep, country_part = text.rpartition(" - ")
        if sep:
            city = ", ".join(p.strip() for p in city_part.split(",") if p.strip())
            return Location(
                city=city or None, country=cls._parse_country(country_part.strip())
            )
        parsed = cls._parse_country(text.strip())
        if isinstance(parsed, Country):
            return Location(country=parsed)
        return Location(city=text.strip())

    @staticmethod
    def _parse_country(text: str) -> Country | str:
        candidates = [text, re.sub(r"\s*\([^)]+\)$", "", text)]
        if match := re.search(r"\(([^)]+)\)$", text):
            candidates.append(match.group(1))
        for candidate in candidates:
            try:
                return Country(candidate)
            except ValueError:
                continue
        return text

    @staticmethod
    def _normalize_url(url: str | None) -> str | None:
        text = (url or "").strip()
        if not text or " " in text:
            return None
        if not text.startswith(("http://", "https://")):
            return f"https://{text}"
        return text

    def _fetch_details(
        self, job_id: str, existing_emails: list[str] | None
    ) -> dict[str, object]:
        """Fetches employment type, remote status, compensation, and company details."""
        try:
            response = self.session.get(
                f"{self.job_page_url}/{job_id}", params={"seo": 1}, headers=headers
            )
            check_status(response)
            job = JobDetails.model_validate(response.json())
        except Exception as e:
            self.warn(f"job {job_id}: {e}")
            return {}

        updates: dict[str, object] = {}
        if job.description:
            updates |= {
                k: v
                for k, v in description_fields(
                    job.description, self.scraper_input.description_format
                ).items()
                if v is not None
            }
        contact_email = None if job.contact.isEmailHidden else job.contact.email
        merged_emails = self._merge_emails(
            updates.get("emails") or existing_emails, contact_email
        )
        if merged_emails:
            updates["emails"] = merged_emails

        if job.employmentTypeKey and job.employmentTypeKey in job_type_labels:
            updates["job_type"] = [job_type_labels[job.employmentTypeKey]]
        if job.locationTypeKey:
            updates["is_remote"] = job.locationTypeKey == "REMOTE"
        if job.locationType:
            updates["work_from_home_type"] = job.locationType
        if job.industryType:
            updates["company_industry"] = job.industryType
        if job.functionalArea:
            updates["job_function"] = job.functionalArea
        if job.company.profile:
            if company_desc := plain_converter(job.company.profile):
                updates["company_description"] = company_desc
        if address := (job.contact.streetAddress or "").strip():
            updates["company_addresses"] = address

        comp = job.compensation
        if comp.vacancies:
            updates["vacancy_count"] = comp.vacancies
        if not comp.isCtcHidden and comp.postedSalary:
            sal = comp.postedSalary
            if sal.minValue is not None or sal.maxValue is not None:
                updates |= Compensation(
                    interval=CompensationInterval.MONTHLY,
                    min_amount=sal.minValue,
                    max_amount=sal.maxValue,
                    currency=sal.currency,
                ).model_dump()

        website = self._normalize_url(job.contact.website)
        apply_url = self._normalize_url(job.other.applyUrl)
        if apply_url:
            updates["job_url_direct"] = apply_url
        elif job.other.isWebJob and website:
            updates["job_url_direct"] = website
        elif website:
            updates["company_url_direct"] = website

        return updates
