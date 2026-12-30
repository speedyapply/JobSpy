import re

from bs4 import BeautifulSoup

from jobspy.linkedin.constant import remote_keywords
from jobspy.model import Country, Location


def criteria(soup: BeautifulSoup, heading: str) -> str | None:
    """
    The value under a heading of the job page's criteria list ("Seniority level", "Employment type", ...)
    """
    h3_tag = soup.find(
        "h3",
        class_="description__job-criteria-subheader",
        string=lambda text: text is not None and heading in text,
    )
    span = (
        h3_tag.find_next_sibling("span", class_="description__job-criteria-text")
        if h3_tag
        else None
    )
    return span.get_text(strip=True) if span else None


def is_job_remote(title: str, location: Location) -> bool:
    """
    A remote keyword in the title or location
    """
    text = f"{title} {location.display_location()}".lower()
    return any(keyword in text for keyword in remote_keywords)


def parse_location(text: str) -> Location:
    """
    "City, State, Country", "City, ST" (US jobs), "City, Country", or one name: a country or an area
    """
    parts = text.split(", ")
    if len(parts) == 3:
        city, state, country = parts
        return Location(city=city, state=state, country=country)
    if len(parts) == 2:
        city, last = parts
        if re.fullmatch(r"[A-Z]{2}", last):
            return Location(city=city, state=last, country=Country.USA)
        return Location(city=city, country=last)
    try:
        Country(text)
        return Location(country=text)
    except ValueError:
        return Location(city=text)


def availability(soup: BeautifulSoup) -> tuple[str, str]:
    """Only the posting header can speak for this job, never related cards."""
    if soup.select_one("form.login__form, form[action*='/checkpoint/'], #captcha"):
        return "unknown", "access_required"
    header = soup.select_one(".top-card-layout, .topcard")
    if header is None:
        return "unknown", "no_signal"
    closed = "no longer accepting applications" in " ".join(
        header.get_text(" ", strip=True).lower().split()
    )
    apply = header.select_one(
        "button.apply-button:not([disabled], [aria-disabled=true], [hidden]), "
        "a.apply-button[href]:not([aria-disabled=true], [hidden])"
    )
    if closed and apply:
        return "unknown", "conflicting_signals"
    if closed:
        return "expired", "explicit_closure_notice"
    if apply:
        return "active", "apply_control"
    return "unknown", "no_signal"
