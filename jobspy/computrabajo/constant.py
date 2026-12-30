from __future__ import annotations

from jobspy.model import Country

# Maps each supported country to its Computrabajo subdomain.
# Pattern: https://<domain>/ofertas-de-trabajo/
COMPUTRABAJO_COUNTRY_DOMAINS: dict[Country, str] = {
    Country.ARGENTINA: "ar.computrabajo.com",
    Country.CHILE: "cl.computrabajo.com",
    Country.COLOMBIA: "co.computrabajo.com",
    Country.COSTARICA: "cr.computrabajo.com",
    Country.ECUADOR: "ec.computrabajo.com",
    Country.MEXICO: "mx.computrabajo.com",
    Country.PANAMA: "pa.computrabajo.com",
    Country.PERU: "pe.computrabajo.com",
    Country.SPAIN: "es.computrabajo.com",
    Country.URUGUAY: "uy.computrabajo.com",
    Country.VENEZUELA: "ve.computrabajo.com",
}

JOBS_PER_PAGE = 20
DEFAULT_DELAY = (1.5, 3.0)

# Base headers without Referer; the scraper adds Referer dynamically per country.
BASE_HEADERS: dict[str, str] = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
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
