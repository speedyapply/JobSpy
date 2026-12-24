"""Public sitemap discovery and typed JSON-LD parsing for Jobylon."""

from __future__ import annotations

import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from pydantic import ValidationError

from jobspy.jobylon.model import CountryName, Organization, Posting
from jobspy.model import Country, JobPost, JobType, Location, Scraper, ScraperInput
from jobspy.util import (
    RequestsRotating,
    check_status,
    create_session,
    description_fields,
)


def normalized(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(
        re.findall(r"\w+", "".join(c for c in text if not unicodedata.combining(c)))
    )


def timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except ValueError:
        return None


def postings(value: object) -> Iterator[object]:
    """Handle JSON-LD objects, arrays and @graph containers."""
    if isinstance(value, list):
        for item in value:
            yield from postings(item)
    elif isinstance(value, dict):
        types = value.get("@type", [])
        if types == "JobPosting" or isinstance(types, list) and "JobPosting" in types:
            yield value
        yield from postings(value.get("@graph", []))


class Jobylon(Scraper):
    base_url = "https://emp.jobylon.com"
    delay = 0.3

    def _get(self, url: str) -> requests.Response | None:
        response = self.session.get(url, allow_redirects=False)
        if response.status_code == 404 or 300 <= response.status_code < 400:
            return None
        check_status(response)
        return response

    def _candidates(self, search: ScraperInput) -> Iterator[tuple[str, str]]:
        response = self._get(f"{self.base_url}/sitemap-jobs.xml")
        if response is None:
            raise ValueError("Jobylon public jobs sitemap is unavailable")
        root = ET.fromstring(response.content)
        if root.tag.rsplit("}", 1)[-1] != "urlset":
            raise ValueError("Expected a Jobylon jobs urlset sitemap")
        seen: set[str] = set()
        terms = normalized(search.search_term or "").split()
        for node in root:
            url = node.findtext("{*}loc", "").strip()
            parsed = urlsplit(url)
            match = re.fullmatch(r"/jobs/(\d+)-[^/]+/", parsed.path)
            if (
                parsed.scheme != "https"
                or parsed.netloc != "emp.jobylon.com"
                or not match
            ):
                continue
            job_id = match.group(1)
            if job_id in seen:
                continue
            seen.add(job_id)
            words = normalized(unquote(parsed.path).replace("-", " ")).split()
            if all(term in words for term in terms):
                yield url, job_id

    @staticmethod
    def _location(
        data: Posting, query: str | None, location_aliases: dict[str, str]
    ) -> Location | None:
        aliases = {
            normalized(key): normalized(value)
            for key, value in location_aliases.items()
        }

        def canonical(value: str) -> str:
            text = aliases.get(normalized(value), normalized(value))
            try:
                return normalized(Country(text).value)
            except ValueError:
                return text

        tokens = [
            word
            for part in (query or "").split(",")
            for word in canonical(part).split()
        ]
        for place in data.jobLocation:
            address = place.address
            country = address.addressCountry
            if isinstance(country, CountryName):
                country = country.name or country.identifier
            tail = (address.streetAddress or "").rsplit(",", 1)[-1].strip()
            if not country:
                candidate = canonical(tail)
                if normalized(tail) in aliases or candidate in {
                    item.value for item in Country
                }:
                    country = candidate
            country_text = canonical(country or "")
            words = normalized(
                " ".join(
                    filter(
                        None,
                        [
                            address.addressLocality,
                            address.addressRegion,
                            address.streetAddress,
                        ],
                    )
                )
            ).split()
            words = [
                word
                for value in words + [country_text]
                for word in canonical(value).split()
            ]
            if all(token in words for token in tokens):
                try:
                    result_country: Country | str | None = Country(country_text)
                except ValueError:
                    result_country = country_text or None
                return Location(
                    city=address.addressLocality,
                    state=address.addressRegion,
                    country=result_country,
                )
        return None

    def _parse(
        self, html: str, url: str, job_id: str, search: ScraperInput, now: datetime
    ) -> JobPost | None:
        soup = BeautifulSoup(html, "html.parser")
        data: Posting | None = None
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                raw: object = json.loads(script.get_text())
            except ValueError:
                continue
            for value in postings(raw):
                try:
                    data = Posting.model_validate(value)
                    break
                except ValidationError as error:
                    self.warn(f"job {job_id}: invalid JobPosting: {error}")
            if data:
                break
        if data is None or not data.title:
            return None
        expires = timestamp(data.validThrough)
        if expires and expires < now:
            return None
        posted = timestamp(data.datePosted)
        if search.hours_old is not None and (
            not posted or posted < now - timedelta(hours=search.hours_old)
        ):
            return None
        location = self._location(
            data, search.location, search.jobylon_location_aliases
        )
        if search.location and location is None:
            return None
        workspace = soup.select_one(".job-detail-workspace")
        workspace_text = (
            normalized(workspace.get_text(" ", strip=True)) if workspace else ""
        )
        remote = True if data.jobLocationType == "TELECOMMUTE" else None
        if workspace_text:
            remote = workspace_text in {
                "remote",
                "remote work",
                "etatyo",
                "distans",
                "fully remote",
            }
        if search.is_remote and remote is not True:
            return None
        types = {
            "fulltime": JobType.FULL_TIME,
            "parttime": JobType.PART_TIME,
            "contract": JobType.CONTRACT,
            "contractor": JobType.CONTRACT,
            "temporary": JobType.TEMPORARY,
            "intern": JobType.INTERNSHIP,
            "internship": JobType.INTERNSHIP,
        }
        job_types = list(
            dict.fromkeys(
                types[key]
                for value in data.employmentType
                if (key := normalized(value).replace(" ", "").replace("_", "")) in types
            )
        )
        if search.job_type and search.job_type not in job_types:
            return None
        company = data.hiringOrganization or Organization()
        apply = soup.select_one(f'a[href="/applications/jobs/{job_id}/create/"]')
        return JobPost(
            id=f"jobylon-{job_id}",
            title=data.title,
            company=company.name,
            job_url=url,
            job_url_direct=urljoin(self.base_url, str(apply["href"]))
            if apply
            else None,
            company_url=company.sameAs,
            company_logo=company.logo,
            location=location,
            date_posted=posted.date() if posted else None,
            is_remote=remote,
            job_type=job_types or None,
        ).model_copy(
            update=description_fields(data.description, search.description_format)
        )

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        search = scraper_input
        self.session = create_session(RequestsRotating(search.proxies), search)
        jobs: list[JobPost] = []
        matched = 0
        now = datetime.now(timezone.utc)
        if search.easy_apply:
            self.fail("Jobylon does not support easy_apply filtering")
            return jobs
        try:
            for index, (url, job_id) in enumerate(self._candidates(search)):
                if index >= search.jobylon_max_pages:
                    self.warn(
                        f"Jobylon reached jobylon_max_pages={search.jobylon_max_pages}; results may be incomplete"
                    )
                    break
                if index:
                    time.sleep(self.delay)
                response = self._get(url)
                if response is None:
                    continue
                job = self._parse(response.text, url, job_id, search, now)
                if job:
                    matched += 1
                    if matched > search.offset:
                        jobs.append(job)
                    if len(jobs) >= search.results_wanted:
                        break
        except Exception as error:
            self.fail(str(error))
        finally:
            self.session.close()
        return jobs
