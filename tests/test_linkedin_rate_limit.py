from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from jobspy.linkedin import LinkedIn
from jobspy.model import ScraperInput, Site


def _search_html(*job_ids: str) -> str:
    cards = []
    for jid in job_ids:
        cards.append(
            f'<div class="base-search-card" data-entity-urn="urn:li:jobPosting:{jid}">'
            f'<h3 class="base-search-card__title">Software Engineer {jid}</h3>'
            '<h4 class="base-search-card__subtitle"><a href="https://www.linkedin.com/company/acme">Acme</a></h4>'
            '<span class="job-search-card__location">Noida, India</span>'
            '<time datetime="2026-12-18"></time>'
            "</div>"
        )
    return "".join(cards)


def _detail_html(jid: str) -> str:
    return (
        '<div class="show-more-less-html__markup">'
        f"<p>Job description for {jid}</p>"
        "</div>"
    )


def _resp(status_code: int, text: str, url: str) -> SimpleNamespace:
    return SimpleNamespace(status_code=status_code, text=text, url=url)


def test_detail_fetches_sleep_between_requests_and_stop_on_429() -> None:
    search_url = (
        "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
    )
    requested_urls: list[str] = []

    class FakeSession:
        rotates = False
        headers: dict[str, str] = {}
        verify = True

        def get(self, url: str, params: dict[str, object] | None = None) -> object:
            requested_urls.append(url)
            if url == search_url:
                return _resp(200, _search_html("101", "102", "103"), url)
            if url.endswith("/101"):
                return _resp(200, _detail_html("101"), url)
            return _resp(429, "", url)

    sleeps: list[float] = []
    scraper = LinkedIn()
    inp = ScraperInput.model_validate(
        {
            "site_name": [Site.LINKEDIN],
            "search_term": "software engineer",
            "results_wanted": 3,
            "fetch_description": True,
        }
    )

    with (
        patch("jobspy.linkedin.RequestsRotating", return_value=FakeSession()),
        patch("jobspy.linkedin.time.sleep", side_effect=lambda s: sleeps.append(s)),
        patch("jobspy.linkedin.random.uniform", return_value=1.5),
    ):
        jobs = scraper.scrape(inp)

    assert len(jobs) == 3
    assert jobs[0].description == "Job description for 101"
    assert jobs[1].description is None
    assert jobs[2].description is None
    # Search + 101 (200) + 102 (429); job 103 is skipped after 429
    assert requested_urls == [
        search_url,
        "https://www.linkedin.com/jobs/view/101",
        "https://www.linkedin.com/jobs/view/102",
    ]
    assert sleeps == [1.5]
    assert len(scraper.warnings) == 1
    assert "429" in scraper.warnings[0]


def test_detail_fetches_skip_sleep_and_short_circuit_when_rotating_proxies() -> None:
    search_url = (
        "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
    )
    requested_urls: list[str] = []

    class FakeRotatingSession:
        rotates = True
        headers: dict[str, str] = {}
        verify = True

        def get(self, url: str, params: dict[str, object] | None = None) -> object:
            requested_urls.append(url)
            if url == search_url:
                return _resp(200, _search_html("201", "202", "203"), url)
            if url.endswith("/202"):
                return _resp(429, "", url)
            jid = url.rsplit("/", 1)[-1]
            return _resp(200, _detail_html(jid), url)

    sleeps: list[float] = []
    scraper = LinkedIn()
    inp = ScraperInput.model_validate(
        {
            "site_name": [Site.LINKEDIN],
            "search_term": "software engineer",
            "results_wanted": 3,
            "fetch_description": True,
            "proxies": ["http://p1:8080", "http://p2:8080"],
        }
    )

    with (
        patch("jobspy.linkedin.RequestsRotating", return_value=FakeRotatingSession()),
        patch("jobspy.linkedin.time.sleep", side_effect=lambda s: sleeps.append(s)),
    ):
        jobs = scraper.scrape(inp)

    assert len(jobs) == 3
    assert jobs[0].description == "Job description for 201"
    assert jobs[1].description is None
    assert jobs[2].description == "Job description for 203"
    assert sleeps == []
    assert len(requested_urls) == 4
