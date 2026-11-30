from __future__ import annotations

import random
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from jobspy.computrabajo.constant import (
    BADGES_CONTAINER_SELECTOR,
    BASE_HEADERS,
    BOX_OFFER_SELECTOR,
    COMPANY_LINK_SELECTOR,
    COMPANY_ROW_SELECTOR,
    COMPUTRABAJO_COUNTRY_DOMAINS,
    DATE_SELECTOR,
    DEFAULT_DELAY,
    DESCRIPTION_SELECTOR,
    JOBS_PER_PAGE,
    TITLE_SELECTOR,
)
from jobspy.computrabajo.util import (
    parse_location,
    parse_relative_date,
    parse_salary,
)
from jobspy.model import (
    Country,
    DescriptionFormat,
    JobPost,
    Scraper,
    ScraperInput,
    Site,
)
from jobspy.util import (
    TLSRotating,
    check_status,
    create_session,
    description_fields,
)


class Computrabajo(Scraper):
    delay = DEFAULT_DELAY

    def __init__(self) -> None:
        super().__init__()
        self.session: TLSRotating | None = None
        self.base_url: str = ""
        self.search_url: str = ""

    def _get_page(self, url: str, params: dict[str, str | int] | None = None) -> str:
        """Fetches a page using the TLS rotating session and returns response text."""
        if self.session is None:
            raise RuntimeError("Session has not been initialized.")
        response = self.session.get(url, params=params or {}, allow_redirects=True)
        check_status(response)
        return response.text

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        country = scraper_input.country_indeed
        if country not in COMPUTRABAJO_COUNTRY_DOMAINS:
            self.warn(
                f"country_indeed {country.value!r} isn't supported by Computrabajo, skipping it"
            )
            return []

        domain = COMPUTRABAJO_COUNTRY_DOMAINS[country]
        self.base_url = f"https://{domain}"
        self.search_url = f"{self.base_url}/ofertas-de-trabajo/"
        headers = {**BASE_HEADERS, "Referer": self.base_url}

        self.session = create_session(
            TLSRotating(scraper_input.proxies),
            scraper_input,
            headers=headers,
        )

        job_list: list[JobPost] = []
        seen_ids: set[str] = set()

        first_page = (scraper_input.offset // JOBS_PER_PAGE) + 1
        page = first_page
        skip = scraper_input.offset % JOBS_PER_PAGE

        params: dict[str, str | int] = {}
        if scraper_input.search_term:
            params["q"] = scraper_input.search_term
        if scraper_input.location:
            params["l"] = scraper_input.location

        while len(job_list) < scraper_input.results_wanted:
            if page > first_page:
                time.sleep(random.uniform(*self.delay))

            self.log.info(f"Computrabajo page: {page}")
            current_params = {**params, "p": page}

            try:
                html = self._get_page(self.search_url, current_params)
            except Exception as e:
                self.fail(f"Computrabajo page {page} fetch failed: {e}")
                break

            soup = BeautifulSoup(html, "html.parser")
            cards: list[Tag] = soup.select(BOX_OFFER_SELECTOR)

            if not cards:
                break

            new_cards = [
                card
                for card in cards
                if (card.get("data-id") or card.get("id")) not in seen_ids
            ]

            for card in cards:
                cid = card.get("data-id") or card.get("id")
                if cid:
                    seen_ids.add(str(cid))

            card_slice = new_cards[skip if page == first_page else 0 :]

            for card in card_slice:
                try:
                    job_post = self._parse_card(card, country)
                except Exception as e:
                    self.log.warning(f"Error parsing Computrabajo job card: {e}")
                    continue

                if job_post is None:
                    continue

                # Filter by remote if specifically requested
                if scraper_input.is_remote and not job_post.is_remote:
                    continue

                job_list.append(job_post)
                if len(job_list) >= scraper_input.results_wanted:
                    break

            if len(cards) < JOBS_PER_PAGE or not new_cards:
                break

            page += 1

        if scraper_input.fetch_description:
            for idx, job in enumerate(job_list):
                if idx > 0:
                    time.sleep(random.uniform(*self.delay))
                desc_data = self._fetch_description(
                    job.job_url, scraper_input.description_format
                )
                job.description = desc_data.get("description")  # type: ignore[assignment]
                job.emails = desc_data.get("emails")  # type: ignore[assignment]

        return job_list

    def _fetch_description(
        self, job_url: str, description_format: DescriptionFormat
    ) -> dict[str, object]:
        """Fetches job detail page and extracts description and emails."""
        try:
            html = self._get_page(job_url)
        except Exception as e:
            self.log.warning(f"Failed to fetch description from {job_url}: {e}")
            return {"description": None, "emails": None}

        soup = BeautifulSoup(html, "html.parser")
        desc_el = soup.select_one(DESCRIPTION_SELECTOR)
        desc_html = str(desc_el) if desc_el else None
        return description_fields(desc_html, description_format)

    def _parse_card(self, card: Tag, country: Country) -> JobPost | None:
        """Parses an individual <article class="box_offer"> element into a JobPost."""
        job_id = card.get("data-id") or card.get("id")
        job_id_str = str(job_id) if job_id else None

        title_el = card.select_one(TITLE_SELECTOR)
        if title_el is None:
            return None

        raw_title = title_el.get_text(strip=True)
        raw_href = title_el.get("href", "")
        # Remove any internal fragment (#...) from URL
        clean_href = raw_href.split("#")[0] if raw_href else ""
        job_url = urljoin(self.base_url, clean_href)

        # Company parsing
        company: str | None = None
        company_link = card.select_one(COMPANY_LINK_SELECTOR)
        if company_link:
            company = company_link.get_text(strip=True)
        else:
            company_row = card.select_one(COMPANY_ROW_SELECTOR)
            if company_row:
                # Remove rating or icon if present
                for tag in company_row.select("span.fx_none, span.icon"):
                    tag.decompose()
                company = company_row.get_text(strip=True) or None

        # Location parsing
        location_el = card.select_one("p.fs16:not(.dFlex) span.mr10")
        if not location_el:
            # Fallback to any non-dFlex p with fs16
            for p in card.select("p.fs16"):
                classes = p.get("class", [])
                if "dFlex" not in classes:
                    location_el = p
                    break
        location_text = location_el.get_text(strip=True) if location_el else None
        location = parse_location(location_text, country)

        # Badges parsing (salary, remote, tags)
        salary_text: str | None = None
        is_remote = False

        badges_container = card.select_one(BADGES_CONTAINER_SELECTOR)
        if badges_container:
            for span in badges_container.select("span"):
                text = span.get_text(strip=True)
                if "$" in text or span.select_one(".icon.i_salary"):
                    salary_text = text
                if (
                    "remoto" in text.lower()
                    or "teletrabajo" in text.lower()
                    or span.select_one(".icon.i_home")
                ):
                    is_remote = True

        # Check title and text for remote indicators as well
        card_text_lower = card.get_text(" ", strip=True).lower()
        if (
            "remoto" in card_text_lower
            or "teletrabajo" in card_text_lower
            or "desde casa" in card_text_lower
        ):
            is_remote = True

        compensation = parse_salary(salary_text)

        # Date posted parsing
        date_el = card.select_one(DATE_SELECTOR)
        date_text = date_el.get_text(strip=True) if date_el else None
        date_posted = parse_relative_date(date_text)

        return JobPost(
            id=job_id_str,
            site=Site.COMPUTRABAJO.value,
            job_url=job_url,
            title=raw_title,
            company=company,
            location=location,
            date_posted=date_posted,
            min_amount=compensation.min_amount if compensation else None,
            max_amount=compensation.max_amount if compensation else None,
            currency=compensation.currency if compensation else None,
            interval=compensation.interval if compensation else None,
            is_remote=is_remote,
        )
