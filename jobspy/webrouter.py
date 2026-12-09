"""Reads a page a board blocked through WebRouter (pip install "python-jobspy[webrouter]")"""

from __future__ import annotations

from importlib.util import find_spec
from typing import Any

INSTALL = (
    'webrouter_fallback needs pip install "python-jobspy[webrouter]" (Python 3.11+)'
)


def available() -> bool:
    return find_spec("web_router") is not None


class WebRouterFetcher:
    """One WebRouter client per search, built on first use"""

    def __init__(self) -> None:
        self._router: Any = None

    def html(self, url: str) -> tuple[str, str]:
        """The page's HTML and the URL it was read from; raises when no backend could read it"""
        if self._router is None:
            from web_router import WebRouter

            # use_environment=False: only keyless backends, so no API key in the
            # environment is picked up and billed without being asked for
            self._router = WebRouter(use_environment=False)
        response = self._router.extract(url, format="html", data_apis=False)
        if not response.documents:
            raise ValueError("WebRouter returned no page")
        document = response.documents[0]
        return str(document.content), str(document.url or url)
