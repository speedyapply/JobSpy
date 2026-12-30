import time
from datetime import datetime, timedelta, timezone

import requests
from pydantic import BaseModel

from jobspy.model import JobPost, JobType, Location, Scraper, ScraperInput
from jobspy.util import RequestsRotating, check_status

HOST = "https://freshremoteroles.com"
PATH = "/api/v1/jobs"


class Label(BaseModel):
    code: str
    label: str


class Card(BaseModel):
    id: str
    title: str
    company: str
    url: str
    location: str | None = None
    published_at: datetime
    technologies: list[Label] = []
    employment_type: Label | None = None


class Page(BaseModel):
    jobs: list[Card]
    next: str | None


class FreshRemoteRoles(Scraper):
    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        jobs: list[JobPost] = []
        path: str | None = PATH
        seen: set[str] = set()
        skip = scraper_input.offset
        query = (scraper_input.search_term or "").casefold().split()
        location = (scraper_input.location or "").strip()
        if len(location) == 2 and location.isascii() and location.isalpha():
            path = PATH + "?country=" + location.upper()
            location = ""
        cutoff = datetime.now(timezone.utc) - timedelta(
            hours=scraper_input.hours_old or 0
        )
        if scraper_input.easy_apply:
            self.warn("easy_apply isn't supported, ignoring it")
        # Do not retry a rate limit or switch IPs within a snapshot.
        with requests.Session() as session:
            if scraper_input.proxies:
                session.proxies.update(
                    RequestsRotating.format_proxy(scraper_input.proxies[0])
                )
            if scraper_input.user_agent:
                session.headers["User-Agent"] = scraper_input.user_agent
            if scraper_input.ca_cert:
                session.verify = str(scraper_input.ca_cert)
            try:
                while path:
                    if path in seen or not (
                        path == PATH or path.startswith(PATH + "?")
                    ):
                        raise ValueError("unexpected next page")
                    if seen:
                        time.sleep(2.1)  # The public API permits 30 calls per minute.
                    seen.add(path)
                    response = session.get(
                        HOST + path, timeout=15, allow_redirects=False
                    )
                    check_status(response)
                    page = Page.model_validate_json(response.content)
                    for card in page.jobs:
                        if scraper_input.hours_old and card.published_at < cutoff:
                            return jobs  # Newest publication first.
                        skills = [t.label for t in card.technologies]
                        text = " ".join([card.title, card.company, *skills]).casefold()
                        if not all(word in text for word in query):
                            continue
                        if location.casefold() not in (card.location or "").casefold():
                            continue
                        kind = (
                            JobType.__members__.get(card.employment_type.code)
                            if card.employment_type
                            else None
                        )
                        if scraper_input.job_type and scraper_input.job_type != kind:
                            continue
                        if skip:
                            skip -= 1
                            continue
                        jobs.append(
                            JobPost(
                                id=f"frr-{card.id}",
                                title=card.title,
                                company=card.company,
                                job_url=card.url,
                                is_remote=True,
                                location=Location(country=card.location)
                                if card.location
                                else None,
                                date_posted=card.published_at.date(),
                                skills=skills or None,
                                job_type=[kind] if kind else None,
                            )
                        )
                        if len(jobs) == scraper_input.results_wanted:
                            return jobs
                    path = page.next
            except Exception as e:
                self.fail(str(e))
        return jobs
