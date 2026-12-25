from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd

from jobspy import scrape_jobs
from jobspy.model import (
    CompensationInterval,
    Country,
    ScraperInput,
    Site,
)

# Frozen HTML Fixture representing real Computrabajo Colombia responses
MOCK_COMPUTRABAJO_HTML = """<!DOCTYPE html>
<html lang="es-CO">
<head><title>Trabajo de python | Computrabajo</title></head>
<body>
<div class="box_offers">
    <!-- Offer 1: Full data with monthly salary in COP -->
    <article class="box_offer" data-id="5FD16930C1DE74D561373E686DCF3405" id="5FD16930C1DE74D561373E686DCF3405">
        <h2 class="fs18 fwB prB">
            <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-ingeniero-desarrollador-junior-python-5FD16930C1DE74D561373E686DCF3405#lc=1">
                Ingeniero Desarrollador Junior Python
            </a>
        </h2>
        <p class="dFlex vm_fx fs16 fc_base mt5">
            <span class="fx_none mr10"><span class="fwB">4,5</span><span class="star"></span></span>
            <a class="fc_base t_ellipsis" href="https://co.computrabajo.com/temporizar" offer-grid-article-company-url="" target="_blank">
                TEMPORIZAR SERVICIOS TEMPORALES SAS
            </a>
        </p>
        <p class="fs16 fc_base mt5">
            <span class="mr10">Bogotá, D.C., Bogotá, D.C.</span>
        </p>
        <div class="fs13 mt15">
            <span class="dIB mr10">
                <span class="icon i_salary"></span>
                $ 2.522.000,00 (Mensual)
            </span>
        </div>
        <p class="fs13 fc_aux mt15">
            Hace 8 horas
        </p>
    </article>

    <!-- Offer 2: Remote / Teletrabajo with company text (no link) and high salary -->
    <article class="box_offer" data-id="C321FCD81F9D977861373E686DCF3405" id="C321FCD81F9D977861373E686DCF3405">
        <h2 class="fs18 fwB prB">
            <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-arquitecto-cloud-teletrabajo-C321FCD81F9D977861373E686DCF3405">
                Arquitecto Cloud / Teletrabajo
            </a>
        </h2>
        <p class="dFlex vm_fx fs16 fc_base mt5">
            Importante empresa del sector
        </p>
        <p class="fs16 fc_base mt5">
            <span class="mr10">Cali, Valle del Cauca</span>
        </p>
        <div class="fs13 mt15">
            <span class="dIB mr10">
                <span class="icon i_salary"></span>
                $ 14.000.000,00 (Mensual)
            </span>
            <span class="dIB mr10">
                <span class="icon i_home"></span>
                Remoto
            </span>
        </div>
        <p class="fs13 fc_aux mt15">
            Ayer
        </p>
    </article>

    <!-- Offer 3: Missing salary (A convenir), hybrid/presential, posted 2 days ago -->
    <article class="box_offer" data-id="ABC12345DEF67890" id="ABC12345DEF67890">
        <h2 class="fs18 fwB prB">
            <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-lider-tecnico-ABC12345DEF67890">
                Líder Técnico de Desarrollo
            </a>
        </h2>
        <p class="dFlex vm_fx fs16 fc_base mt5">
            <a class="fc_base t_ellipsis" href="https://co.computrabajo.com/globant">
                Globant Colombia
            </a>
        </p>
        <p class="fs16 fc_base mt5">
            <span class="mr10">Medellín, Antioquia</span>
        </p>
        <div class="fs13 mt15">
            <span class="dIB mr10">
                A convenir
            </span>
        </div>
        <p class="fs13 fc_aux mt15">
            Hace 2 días
        </p>
    </article>

    <!-- Offer 4: Salary range in COP, hourly or monthly -->
    <article class="box_offer" data-id="SALRANGE99999" id="SALRANGE99999">
        <h2 class="fs18 fwB prB">
            <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-desarrollador-backend-SALRANGE99999">
                Desarrollador Backend Senior
            </a>
        </h2>
        <p class="dFlex vm_fx fs16 fc_base mt5">
            Tech Solutions SAS
        </p>
        <p class="fs16 fc_base mt5">
            <span class="mr10">Barranquilla, Atlántico</span>
        </p>
        <div class="fs13 mt15">
            <span class="dIB mr10">
                <span class="icon i_salary"></span>
                $ 5.000.000,00 a $ 8.000.000,00 (Mensual)
            </span>
        </div>
        <p class="fs13 fc_aux mt15">
            Hace 3 semanas
        </p>
    </article>
</div>
</body>
</html>
"""


def test_site_enum_contains_computrabajo():
    """Verify Site enum registers COMPUTRABAJO with value 'computrabajo'."""
    assert hasattr(Site, "COMPUTRABAJO")
    assert Site.COMPUTRABAJO.value == "computrabajo"


def test_scraper_mapping_contains_computrabajo():
    """Verify JobSpy's SCRAPER_MAPPING includes Site.COMPUTRABAJO."""
    from jobspy import SCRAPER_MAPPING
    from jobspy.computrabajo import Computrabajo

    assert Site.COMPUTRABAJO in SCRAPER_MAPPING
    assert SCRAPER_MAPPING[Site.COMPUTRABAJO] is Computrabajo


def test_parse_salary():
    """Verify Colombian peso compensation string parsing."""
    from jobspy.computrabajo.util import parse_salary

    # Single amount monthly
    comp1 = parse_salary("$ 2.522.000,00 (Mensual)")
    assert comp1 is not None
    assert comp1.min_amount == 2522000.0
    assert comp1.max_amount == 2522000.0
    assert comp1.currency == "COP"
    assert comp1.interval == CompensationInterval.MONTHLY

    # Range amount monthly
    comp2 = parse_salary("$ 5.000.000,00 a $ 8.000.000,00 (Mensual)")
    assert comp2 is not None
    assert comp2.min_amount == 5000000.0
    assert comp2.max_amount == 8000000.0
    assert comp2.currency == "COP"
    assert comp2.interval == CompensationInterval.MONTHLY

    # Large amount
    comp3 = parse_salary("$ 14.000.000,00 (Mensual)")
    assert comp3 is not None
    assert comp3.min_amount == 14000000.0
    assert comp3.max_amount == 14000000.0
    assert comp3.currency == "COP"
    assert comp3.interval == CompensationInterval.MONTHLY

    # Non-salary text or missing
    assert parse_salary("A convenir") is None
    assert parse_salary(None) is None
    assert parse_salary("") is None


def test_parse_relative_date():
    """Verify parsing relative Spanish dates from Computrabajo."""
    from jobspy.computrabajo.util import parse_relative_date

    today = date.today()
    assert parse_relative_date("Hace 8 horas") == today
    assert parse_relative_date("Hace 25 minutos") == today
    assert parse_relative_date("Ayer") == today - timedelta(days=1)
    assert parse_relative_date("Hace 2 días") == today - timedelta(days=2)
    assert parse_relative_date("Hace 3 semanas") == today - timedelta(days=21)
    assert parse_relative_date("Hace 1 mes") == today - timedelta(days=30)
    assert parse_relative_date(None) is None


def test_parse_location():
    """Verify parsing city, department and country for any supported country."""
    from jobspy.computrabajo.util import parse_location

    loc1 = parse_location("Bogotá, D.C., Bogotá, D.C.", Country.COLOMBIA)
    assert loc1.city == "Bogotá, D.C."
    assert loc1.state == "Bogotá, D.C."
    assert loc1.country == Country.COLOMBIA

    loc2 = parse_location("Cali, Valle del Cauca", Country.COLOMBIA)
    assert loc2.city == "Cali"
    assert loc2.state == "Valle del Cauca"
    assert loc2.country == Country.COLOMBIA

    loc3 = parse_location("Medellín, Antioquia", Country.COLOMBIA)
    assert loc3.city == "Medellín"
    assert loc3.state == "Antioquia"
    assert loc3.country == Country.COLOMBIA

    loc4 = parse_location("Ciudad de México, CDMX", Country.MEXICO)
    assert loc4.city == "Ciudad de México"
    assert loc4.state == "CDMX"
    assert loc4.country == Country.MEXICO


def test_computrabajo_scraper_scrape_with_fixture():
    """Verify Computrabajo scraper extracts all fields correctly from HTML fixture."""
    from jobspy.computrabajo import Computrabajo

    scraper = Computrabajo()
    scraper_input = ScraperInput(
        site_name=[Site.COMPUTRABAJO],
        search_term="Python",
        location="Bogota",
        results_wanted=10,
        country_indeed=Country.COLOMBIA,
    )

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = MOCK_COMPUTRABAJO_HTML

    with patch.object(scraper, "_get_page", return_value=MOCK_COMPUTRABAJO_HTML):
        jobs = scraper.scrape(scraper_input)

    assert len(jobs) == 4

    # Job 1 verification
    j1 = jobs[0]
    assert j1.id == "5FD16930C1DE74D561373E686DCF3405"
    assert j1.title == "Ingeniero Desarrollador Junior Python"
    assert j1.company == "TEMPORIZAR SERVICIOS TEMPORALES SAS"
    assert (
        j1.job_url
        == "https://co.computrabajo.com/ofertas-de-trabajo/oferta-de-trabajo-de-ingeniero-desarrollador-junior-python-5FD16930C1DE74D561373E686DCF3405"
    )
    assert j1.location.city == "Bogotá, D.C."
    assert j1.location.state == "Bogotá, D.C."
    assert j1.location.country == Country.COLOMBIA
    assert j1.min_amount == 2522000.0
    assert j1.max_amount == 2522000.0
    assert j1.currency == "COP"
    assert j1.interval == CompensationInterval.MONTHLY
    assert j1.date_posted == date.today()
    assert j1.is_remote is False

    # Job 2 verification (Remote and plain text company)
    j2 = jobs[1]
    assert j2.id == "C321FCD81F9D977861373E686DCF3405"
    assert j2.title == "Arquitecto Cloud / Teletrabajo"
    assert j2.company == "Importante empresa del sector"
    assert j2.location.city == "Cali"
    assert j2.location.state == "Valle del Cauca"
    assert j2.min_amount == 14000000.0
    assert j2.max_amount == 14000000.0
    assert j2.currency == "COP"
    assert j2.is_remote is True
    assert j2.date_posted == date.today() - timedelta(days=1)

    # Job 3 verification (No salary, resilient degrade)
    j3 = jobs[2]
    assert j3.id == "ABC12345DEF67890"
    assert j3.title == "Líder Técnico de Desarrollo"
    assert j3.company == "Globant Colombia"
    assert j3.location.city == "Medellín"
    assert j3.min_amount is None
    assert j3.max_amount is None
    assert j3.currency is None
    assert j3.interval is None
    assert j3.date_posted == date.today() - timedelta(days=2)
    assert j3.is_remote is False

    # Job 4 verification (Salary range)
    j4 = jobs[3]
    assert j4.id == "SALRANGE99999"
    assert j4.title == "Desarrollador Backend Senior"
    assert j4.company == "Tech Solutions SAS"
    assert j4.min_amount == 5000000.0
    assert j4.max_amount == 8000000.0
    assert j4.currency == "COP"
    assert j4.interval == CompensationInterval.MONTHLY
    assert j4.date_posted == date.today() - timedelta(days=21)


def test_scrape_jobs_computrabajo_dataframe_integration():
    """Verify high-level scrape_jobs returns a DataFrame with expected columns for Computrabajo."""
    from jobspy.computrabajo import Computrabajo

    with patch.object(Computrabajo, "_get_page", return_value=MOCK_COMPUTRABAJO_HTML):
        df = scrape_jobs(
            site_name="computrabajo",
            search_term="Python",
            location="Bogota",
            results_wanted=4,
            country_indeed="colombia",
        )

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 4
    assert "title" in df.columns
    assert "company" in df.columns
    assert "job_url" in df.columns
    assert "min_amount" in df.columns
    assert "location" in df.columns
    assert df.iloc[0]["title"] == "Ingeniero Desarrollador Junior Python"
    assert df.iloc[0]["company"] == "TEMPORIZAR SERVICIOS TEMPORALES SAS"


MOCK_DETAIL_HTML = """<!DOCTYPE html>
<html lang="es-CO">
<head><title>Detalle de oferta</title></head>
<body>
<div class="box_detail">
    <p class="mbB">
        Buscamos Ingeniero Desarrollador Junior con experiencia en Python y Django.
        Interesados enviar hoja de vida a reclutamiento@temporizar.com o talento@techcorp.co.
        Requisitos minimos:
        - 1 ano de experiencia en desarrollo web
        - Conocimiento en bases de datos SQL
    </p>
</div>
</body>
</html>
"""


def test_computrabajo_fetch_description_success():
    """Verify that when fetch_description=True, description and emails are populated."""
    from jobspy.computrabajo import Computrabajo

    scraper = Computrabajo()
    scraper_input = ScraperInput(
        site_name=[Site.COMPUTRABAJO],
        search_term="Python",
        results_wanted=1,
        fetch_description=True,
        country_indeed=Country.COLOMBIA,
    )

    def mock_get_page(url, params=None):
        if "ofertas-de-trabajo" in url and "oferta-de-trabajo-de-" in url:
            return MOCK_DETAIL_HTML
        return MOCK_COMPUTRABAJO_HTML

    with patch.object(scraper, "_get_page", side_effect=mock_get_page):
        jobs = scraper.scrape(scraper_input)

    assert len(jobs) == 1
    j1 = jobs[0]
    assert j1.description is not None
    assert "Buscamos Ingeniero Desarrollador Junior" in j1.description
    assert j1.emails is not None
    assert "reclutamiento@temporizar.com" in j1.emails
    assert "talento@techcorp.co" in j1.emails


def test_computrabajo_fetch_description_resilience_on_error():
    """Verify that if fetching description fails (e.g. 404/network error), job record is retained."""
    from jobspy.computrabajo import Computrabajo

    scraper = Computrabajo()
    scraper_input = ScraperInput(
        site_name=[Site.COMPUTRABAJO],
        search_term="Python",
        results_wanted=1,
        fetch_description=True,
        country_indeed=Country.COLOMBIA,
    )

    def mock_get_page(url, params=None):
        if "ofertas-de-trabajo" in url and "oferta-de-trabajo-de-" in url:
            raise ValueError("404 Not Found")
        return MOCK_COMPUTRABAJO_HTML

    with patch.object(scraper, "_get_page", side_effect=mock_get_page):
        jobs = scraper.scrape(scraper_input)

    assert len(jobs) == 1
    j1 = jobs[0]
    assert j1.id == "5FD16930C1DE74D561373E686DCF3405"
    assert j1.description is None
    assert j1.emails is None


def test_computrabajo_multi_country_mexico():
    """Verify Computrabajo uses the country-specific domain and Country on Location."""
    from jobspy.computrabajo import Computrabajo

    scraper = Computrabajo()
    scraper_input = ScraperInput(
        site_name=[Site.COMPUTRABAJO],
        search_term="Python",
        results_wanted=1,
        country_indeed=Country.MEXICO,
    )

    called_urls: list[str] = []

    def mock_get_page(url, params=None):
        called_urls.append(url)
        return MOCK_COMPUTRABAJO_HTML

    with patch.object(scraper, "_get_page", side_effect=mock_get_page):
        jobs = scraper.scrape(scraper_input)

    assert len(jobs) == 1
    assert called_urls[0] == "https://mx.computrabajo.com/ofertas-de-trabajo/"
    assert jobs[0].job_url.startswith("https://mx.computrabajo.com/")
    assert jobs[0].location is not None
    assert jobs[0].location.country == Country.MEXICO


def test_computrabajo_unsupported_country_warns_and_returns_empty():
    """Verify unsupported country_indeed logs a warning and returns an empty list."""
    from jobspy.computrabajo import Computrabajo

    scraper = Computrabajo()
    scraper_input = ScraperInput(
        site_name=[Site.COMPUTRABAJO],
        search_term="Python",
        results_wanted=5,
        country_indeed=Country.USA,
    )

    with patch.object(scraper, "_get_page") as mock_get:
        jobs = scraper.scrape(scraper_input)

    assert jobs == []
    mock_get.assert_not_called()
    assert len(scraper.warnings) == 1
    assert "isn't supported by Computrabajo" in scraper.warnings[0]
