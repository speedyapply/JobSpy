from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from urllib.parse import quote

from pydantic import ValidationError

from jobspy.cerulean.model import ApiWarning, Job, JobDetails, JobSearch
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

BASE_URL = "https://ceruleanjobs.com"
MAX_LIMIT = 48
MAX_OFFSET = 10_000
JOB_TYPES = {
    JobType.FULL_TIME: "full-time",
    JobType.PART_TIME: "part-time",
    JobType.CONTRACT: "contract",
    JobType.TEMPORARY: "temporary",
    JobType.INTERNSHIP: "internship",
    JobType.PER_DIEM: "per-diem",
    JobType.OTHER: "other",
    JobType.VOLUNTEER: "volunteer",
}
TYPE_BY_SLUG = {slug: job_type for job_type, slug in JOB_TYPES.items()}
PAY_INTERVALS = {
    "annual": CompensationInterval.YEARLY,
    "monthly": CompensationInterval.MONTHLY,
    "weekly": CompensationInterval.WEEKLY,
    "daily": CompensationInterval.DAILY,
    "hourly": CompensationInterval.HOURLY,
}


class Cerulean(Scraper):
    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        if scraper_input.is_remote or scraper_input.easy_apply:
            self.warn(
                "Cerulean cannot filter for remote or easy-apply jobs; skipping this board"
            )
            return []
        if scraper_input.location and scraper_input.distance not in (None, 50):
            self.warn(
                "Cerulean matches a named location and ignores the distance radius"
            )
        cutoff = (
            datetime.now(timezone.utc).timestamp() - scraper_input.hours_old * 3600
            if scraper_input.hours_old is not None
            else None
        )
        self.scraper_input = scraper_input
        offset = scraper_input.offset
        params: dict[str, str | int] = {}
        if scraper_input.search_term:
            params["query"] = scraper_input.search_term
        if scraper_input.location:
            params["location"] = scraper_input.location
        if scraper_input.job_type:
            params["employment-type"] = JOB_TYPES[scraper_input.job_type]

        jobs: list[JobPost] = []
        seen: set[str] = set()
        with create_session(
            RequestsRotating(scraper_input.proxies),
            scraper_input,
            {
                "User-Agent": "JobSpy (+https://github.com/speedyapply/JobSpy)",
                "Accept": "application/json",
            },
        ) as self.session:
            while len(jobs) < scraper_input.results_wanted:
                if offset > MAX_OFFSET:
                    self.warn(f"Cerulean supports search offsets up to {MAX_OFFSET}")
                    break
                remaining = scraper_input.results_wanted - len(jobs)
                limit = MAX_LIMIT if cutoff is not None else min(remaining, MAX_LIMIT)
                try:
                    response = self.session.get(
                        f"{BASE_URL}/api/search",
                        params=params | {"offset": offset, "limit": limit},
                    )
                    check_status(response)
                    page = JobSearch.model_validate(response.json())
                    if page.offset != offset:
                        raise ValueError(
                            f"requested offset {offset}, received {page.offset}"
                        )
                except Exception as exc:
                    self.fail(f"search at offset {offset}: {exc}")
                    break

                self._warnings(page.warnings)
                # A snapshot built before the cutoff contains no eligible jobs,
                # regardless of how its keyword results are ranked.
                if (
                    cutoff is not None
                    and page.indexBuiltAt is not None
                    and page.indexBuiltAt.timestamp() < cutoff
                ):
                    break
                for raw in page.results:
                    try:
                        card = Job.model_validate(raw)
                    except ValidationError as exc:
                        self.log.warning("skipping malformed Cerulean listing: %s", exc)
                        continue
                    if card.slug in seen:
                        continue
                    seen.add(card.slug)
                    # Keyword searches are relevance-ranked; an older result can
                    # precede an eligible one on a later page.
                    if cutoff is not None and (
                        card.datePosted is None or card.datePosted.timestamp() < cutoff
                    ):
                        continue
                    job = self._job(card)
                    if job is not None:
                        jobs.append(job)
                        if len(jobs) == scraper_input.results_wanted:
                            break
                if not page.hasMore or not page.results:
                    break
                offset += len(page.results)
        return jobs

    def _warnings(self, warnings: list[ApiWarning]) -> None:
        for warning in warnings:
            message = warning.message
            if warning.suggestions:
                message += f" Suggestions: {', '.join(warning.suggestions)}."
            if message not in self.warnings:
                self.warn(message)

    def _job(self, card: Job) -> JobPost | None:
        detail = None
        if self.scraper_input.fetch_description:
            try:
                response = self.session.get(
                    f"{BASE_URL}/api/jobs/{quote(card.slug, safe='')}"
                )
                if response.status_code == 404:
                    return None
                check_status(response)
                detail = JobDetails.model_validate(response.json())
                self._warnings(detail.warnings)
                if detail.status == "closed":
                    return None
            except Exception as exc:
                self.warn(f"details for {card.slug}: {exc}; using search excerpt")

        excerpt = card.description or card.summary
        html = escape(excerpt) if excerpt else None
        if detail is not None:
            html = detail.description_html(excerpt)
        fields = description_fields(html, self.scraper_input.description_format)
        job_type = TYPE_BY_SLUG.get(card.employmentType)
        pay = detail.compensation if detail else None
        return JobPost(
            id=f"cerulean-{card.slug}",
            job_url=card.url,
            title=card.title,
            company=card.brand.name or None,
            company_url=card.brand.url or None,
            company_logo=card.brand.logoUrl,
            location=Location(
                city=card.city or None,
                state=card.region or None,
                country=card.country or None,
            ),
            date_posted=card.datePosted.astimezone(timezone.utc).date()
            if card.datePosted
            else None,
            job_type=[job_type] if job_type else None,
            job_level=card.seniorityLevel or None,
            job_function=card.department or None,
            company_industry=card.industry or None,
            company_description=detail.employerOverview if detail else None,
            skills=(detail.skills or None) if detail else None,
            interval=PAY_INTERVALS.get(pay.period or "") if pay else None,
            currency=pay.currency if pay else None,
            min_amount=pay.min if pay else None,
            max_amount=pay.max if pay else None,
        ).model_copy(update=fields)
