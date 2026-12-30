from datetime import datetime, timedelta, timezone
from html import escape

from pydantic import BaseModel

from jobspy.model import (
    CompensationInterval,
    JobPost,
    JobType,
    Location,
    Scraper,
    ScraperInput,
)
from jobspy.util import (
    RequestsRotating,
    check_status,
    create_session,
    description_fields,
)

URL = "https://api.thejobsapi.com/v1/demo/jobs"
PERIODS = {
    "HOUR": CompensationInterval.HOURLY,
    "DAY": CompensationInterval.DAILY,
    "WEEK": CompensationInterval.WEEKLY,
    "MONTH": CompensationInterval.MONTHLY,
    "YEAR": CompensationInterval.YEARLY,
}


class Pay(BaseModel):
    min: float | None = None
    max: float | None = None
    currency: str | None = None
    period: str | None = None
    source: str | None = None


class Place(BaseModel):
    label: str
    state: str | None = None


class Posting(BaseModel):
    id: int
    title: str
    organization: str
    url: str
    apply_url: str | None = None
    posted_at: datetime | None = None
    description_text: str | None = None
    locations: list[Place] = []
    employment_types: list[str] = []
    remote: bool | None = None
    salary: Pay | None = None

    def match(self, filters: ScraperInput, cutoff: datetime | None) -> JobPost | None:
        if filters.is_remote and not self.remote:
            return None
        if cutoff and (not self.posted_at or self.posted_at < cutoff):
            return None
        text = f"{self.title} {self.organization}".casefold()
        if not all(
            term in text for term in (filters.search_term or "").casefold().split()
        ):
            return None
        location = (filters.location or "").strip().casefold()
        if location not in ("", "us", "usa", "united states") and not any(
            (
                location == (p.state or "").casefold()
                if len(location) == 2
                else location in p.label.casefold()
            )
            for p in self.locations
        ):
            return None
        kinds = [
            JobType.CONTRACT if code == "CONTRACTOR" else JobType[code]
            for code in self.employment_types
            if code == "CONTRACTOR" or code in JobType.__members__
        ]
        if filters.job_type and filters.job_type not in kinds:
            return None
        pay = self.salary if self.salary and self.salary.source == "employer" else Pay()
        labels = "; ".join(dict.fromkeys(p.label for p in self.locations))
        html = (
            escape(self.description_text).replace("\n", "<br>")
            if self.description_text
            else None
        )
        return JobPost(
            id=f"tja-{self.id}",
            title=self.title,
            company=self.organization,
            job_url=self.url,
            job_url_direct=self.apply_url,
            location=Location(country=labels or "USA"),
            is_remote=self.remote,
            date_posted=self.posted_at.date() if self.posted_at else None,
            job_type=kinds or None,
            min_amount=pay.min,
            max_amount=pay.max,
            currency=pay.currency,
            interval=PERIODS.get(pay.period or ""),
        ).model_copy(update=description_fields(html, filters.description_format))


class Page(BaseModel):
    jobs: list[Posting]
    next_cursor: str | None


class TheJobsAPI(Scraper):
    """Filter the public daily US feed locally. No search terms leave the client."""

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        if scraper_input.easy_apply:
            self.warn("easy_apply isn't supported, ignoring it")
        cutoff = None
        if scraper_input.hours_old:
            cutoff = datetime.now(timezone.utc) - timedelta(
                hours=scraper_input.hours_old
            )
        jobs: list[JobPost] = []
        seen: set[int] = set()
        skip = scraper_input.offset
        params = {"limit": "100"}
        with create_session(
            RequestsRotating(scraper_input.proxies), scraper_input
        ) as session:
            try:
                for _ in range(5):  # 500 listings in the daily feed
                    response = session.get(URL, params=params)
                    check_status(response)
                    page = Page.model_validate_json(response.content)
                    for posting in page.jobs:
                        if posting.id in seen:
                            continue
                        seen.add(posting.id)
                        job = posting.match(scraper_input, cutoff)
                        if not job:
                            continue
                        if skip:
                            skip -= 1
                            continue
                        jobs.append(job)
                        if len(jobs) == scraper_input.results_wanted:
                            return jobs
                    if not page.next_cursor:
                        break
                    if page.next_cursor == params.get("cursor"):
                        raise ValueError("repeated jobs cursor")
                    params = {"limit": "100", "cursor": page.next_cursor}
            except Exception as e:
                self.fail(str(e))
        return jobs
