"""One hosted public listing sample. Never used as a fallback for another board."""

from __future__ import annotations

from datetime import date

import requests
from pydantic import BaseModel, Field

from jobspy.linkedin import LinkedIn
from jobspy.linkedin.util import is_job_remote, parse_location
from jobspy.model import JobPost, Scraper, ScraperInput
from jobspy.util import RequestsRotating, create_session

SAMPLE_SIZE = 10


class Card(BaseModel):
    job_id: str = Field(alias="jobId", pattern=r"^[0-9]{5,18}$")
    title: str
    company: str = Field(alias="companyName")
    location: str = ""
    posted: str = Field("", alias="postedDate")
    salary: str = Field("", max_length=300)

    def job(self) -> JobPost:
        try:
            posted = date.fromisoformat(self.posted)
        except ValueError:
            posted = None
        location = parse_location(self.location) if self.location else None
        pay = LinkedIn._parse_salary(self.salary)
        return JobPost(
            id=f"li-{self.job_id}",
            job_url=f"{LinkedIn.base_url}/jobs/view/{self.job_id}",
            title=self.title.strip(),
            company=self.company.strip() or None,
            location=location,
            is_remote=is_job_remote(self.title, location) if location else None,
            date_posted=posted,
            interval=pay.interval,
            min_amount=pay.min_amount,
            max_amount=pay.max_amount,
            currency=pay.currency,
        )


class Tensorust(Scraper):
    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        term = (scraper_input.search_term or "").strip()
        location = (scraper_input.location or "").strip()
        if not term or not location or max(len(term), len(location)) > 100:
            self.fail("search_term and location must each contain 1 to 100 characters")
            return []
        if scraper_input.offset >= SAMPLE_SIZE:
            self.fail("offset must be below 10 for this single-page source")
            return []
        for name in (
            "hours_old",
            "job_type",
            "easy_apply",
            "linkedin_company_ids",
            "fetch_description",
        ):
            if getattr(scraper_input, name):
                self.warn(f"{name} isn't supported, ignoring it")
        if scraper_input.distance not in (None, 50):
            self.warn("distance isn't supported, ignoring it")

        with create_session(
            RequestsRotating(scraper_input.proxies), scraper_input
        ) as session:
            try:
                response = session.post(
                    "https://tools.tensorust.com/api/linkedin-jobs?channel=jobspy",
                    json={
                        "source": "public",
                        "queries": [{"keywords": term, "location": location}],
                        "paid": False,
                    },
                    allow_redirects=False,
                    timeout=30,
                )
                if response.status_code != 200:
                    self.fail(f"public job search returned HTTP {response.status_code}")
                    return []
                data = response.json()
            except (requests.RequestException, ValueError):
                self.fail("public job search failed or returned invalid JSON")
                return []

        if (
            not isinstance(data, dict)
            or data.get("paid") is not False
            or not isinstance(data.get("jobs"), list)
            or not isinstance(data.get("warnings"), list)
        ):
            self.fail("invalid public search response")
            return []
        # Never log search terms, raw upstream warnings or personal data.
        if data["warnings"] and not data["jobs"]:
            if data["warnings"] != [
                f"{term} · {location}: no public results returned."
            ]:
                self.fail("public job listings unavailable")
            return []

        jobs: dict[str, JobPost] = {}
        for row in data["jobs"][:SAMPLE_SIZE]:
            try:
                card = Card.model_validate(row)
                if card.title.strip():
                    jobs[card.job_id] = card.job()
            except ValueError:
                continue
        if not jobs and data["jobs"]:
            self.fail("no usable public job cards")
            return []
        if data["warnings"] or len(jobs) < len(data["jobs"]):
            self.warn("public job sample is incomplete")
        offset = scraper_input.offset
        stop = offset + scraper_input.results_wanted
        if (
            len(jobs) == SAMPLE_SIZE
            and stop > SAMPLE_SIZE
            and not scraper_input.is_remote
        ):
            self.warn(
                "Free sample limited to 10. Narrow your search or review the separate "
                "$4.99 seven-day web report (no renewal, does not raise the JobSpy limit): "
                "https://tools.tensorust.com/linkedin-jobs?channel=jobspy#intent=expand"
            )
        return [
            job for job in jobs.values() if not scraper_input.is_remote or job.is_remote
        ][offset:stop]
