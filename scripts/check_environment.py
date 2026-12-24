"""Check runtime imports and representative dependency operations offline."""

from importlib import import_module
from importlib.metadata import version

import pandas as pd
import requests
from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests
from markdownify import markdownify
from pydantic import BaseModel

from jobspy.model import ScraperInput, Site

for module in (
    "linkedin",
    "jobylon",
    "indeed",
    "glassdoor",
    "google",
    "ziprecruiter",
    "bayt",
    "naukri",
    "bdjobs",
    "hellowork",
    "seek",
):
    import_module(f"jobspy.{module}")

assert pd.DataFrame({"salary": [100, 200]}).salary.sum() == 300
assert BeautifulSoup("<h1>Jobs</h1>", "html.parser").h1.text == "Jobs"
assert "Jobs" in markdownify("<strong>Jobs</strong>")
assert requests.Request("GET", "https://example.com").prepare().method == "GET"
with curl_requests.Session(impersonate="chrome"):
    pass
assert issubclass(ScraperInput, BaseModel)
assert ScraperInput(site_name=[Site.LINKEDIN]).site_name == [Site.LINKEDIN]

for package in (
    "python-jobspy",
    "requests",
    "beautifulsoup4",
    "pandas",
    "pydantic",
    "curl-cffi",
    "markdownify",
):
    print(f"{package}: {version(package)}")
print("All runtime imports, scraper imports and offline smoke checks passed.")
