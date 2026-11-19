from __future__ import annotations

BASE_URL = "https://co.computrabajo.com"
SEARCH_URL = f"{BASE_URL}/ofertas-de-trabajo/"

JOBS_PER_PAGE = 20
DEFAULT_DELAY = (1.5, 3.0)

DEFAULT_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Referer": BASE_URL,
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
}

BOX_OFFER_SELECTOR = "article.box_offer"
TITLE_SELECTOR = "h2 a.js-o-link"
COMPANY_LINK_SELECTOR = "p.dFlex a.fc_base, a[offer-grid-article-company-url]"
COMPANY_ROW_SELECTOR = "p.dFlex"
DATE_SELECTOR = "p.fs13.fc_aux.mt15"
BADGES_CONTAINER_SELECTOR = "div.fs13.mt15"
DESCRIPTION_SELECTOR = "p.mbB"

