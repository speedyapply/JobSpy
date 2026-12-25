from __future__ import annotations

import re
from datetime import date, timedelta

from jobspy.model import (
    Compensation,
    CompensationInterval,
    Country,
    Location,
)

SPANISH_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def parse_salary(salary_text: str | None) -> Compensation | None:
    """Parses Colombian compensation string to Compensation model.

    Examples:
        - "$ 2.522.000,00 (Mensual)" -> min=2522000.0, max=2522000.0, currency="COP", interval="monthly"
        - "$ 5.000.000,00 a $ 8.000.000,00 (Mensual)" -> min=5000000.0, max=8000000.0
        - "A convenir" -> None
    """
    if not salary_text:
        return None

    clean = salary_text.strip()
    if "a convenir" in clean.lower():
        return None

    # Detect interval
    lower = clean.lower()
    interval = CompensationInterval.MONTHLY
    if "hora" in lower:
        interval = CompensationInterval.HOURLY
    elif "diari" in lower or "día" in lower or "dia" in lower:
        interval = CompensationInterval.DAILY
    elif "seman" in lower:
        interval = CompensationInterval.WEEKLY
    elif "anual" in lower:
        interval = CompensationInterval.YEARLY
    elif "mensual" in lower:
        interval = CompensationInterval.MONTHLY

    # Extract all monetary amounts formatted like "$ 2.522.000,00" or "$ 5.000.000"
    matches = re.findall(r"\$\s*([\d\.]+)(?:,(\d{2}))?", clean)
    if not matches:
        return None

    amounts: list[float] = []
    for whole, decimal in matches:
        cleaned_str = whole.replace(".", "")
        if decimal:
            cleaned_str = f"{cleaned_str}.{decimal}"
        try:
            amounts.append(float(cleaned_str))
        except ValueError:
            continue

    if not amounts:
        return None

    if len(amounts) == 1:
        min_amount = amounts[0]
        max_amount = amounts[0]
    else:
        min_amount = min(amounts)
        max_amount = max(amounts)

    return Compensation(
        min_amount=min_amount,
        max_amount=max_amount,
        currency="COP",
        interval=interval,
    )


def parse_relative_date(date_text: str | None) -> date | None:
    """Parses relative Spanish date expressions from Computrabajo to a date object.

    Examples:
        - "Hace 8 horas", "Hace 20 minutos" -> today
        - "Ayer" -> today - 1 day
        - "Hace 2 días" -> today - 2 days
        - "Hace 3 semanas" -> today - 21 days
        - "Hace 1 mes" -> today - 30 days
        - "23 de octubre" -> specific date in current/previous year
    """
    if not date_text:
        return None

    clean = date_text.strip().lower()
    today = date.today()

    if any(unit in clean for unit in ("hora", "minuto", "segundo", "momento", "hoy")):
        return today

    if "ayer" in clean:
        return today - timedelta(days=1)

    # Days
    match_days = re.search(r"hace\s+(\d+)\s+d[íi]as?", clean)
    if match_days:
        return today - timedelta(days=int(match_days.group(1)))

    # Weeks
    match_weeks = re.search(r"hace\s+(\d+)\s+semanas?", clean)
    if match_weeks:
        return today - timedelta(days=int(match_weeks.group(1)) * 7)

    # Months
    match_months = re.search(r"hace\s+(\d+)\s+mes(?:es)?", clean)
    if match_months:
        return today - timedelta(days=int(match_months.group(1)) * 30)

    # Absolute date: e.g. "23 de octubre"
    match_abs = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)", clean)
    if match_abs:
        day = int(match_abs.group(1))
        month_name = match_abs.group(2)
        month = SPANISH_MONTHS.get(month_name)
        if month:
            candidate = date(today.year, month, day)
            if candidate > today:
                candidate = date(today.year - 1, month, day)
            return candidate

    return None


def parse_location(
    location_text: str | None, country: Country = Country.COLOMBIA
) -> Location:
    """Parses a Computrabajo location string into a normalized Location model.

    Works for all supported Computrabajo countries (Colombia, Mexico, Argentina, etc.).
    The country parameter sets the Location.country field on the returned model.

    Examples:
        - "Bogotá, D.C., Bogotá, D.C." -> city="Bogotá, D.C.", state="Bogotá, D.C."
        - "Medellín, Antioquia"         -> city="Medellín", state="Antioquia"
        - "Ciudad de México, CDMX"      -> city="Ciudad de México", state="CDMX"
    """
    if not location_text:
        return Location(country=country)

    clean = location_text.strip()
    if clean.lower() in (country.value, f"en {country.value}"):
        return Location(country=country)

    # Special handling for Bogotá, D.C. repeated pattern
    if "Bogotá, D.C." in clean:
        return Location(
            city="Bogotá, D.C.",
            state="Bogotá, D.C.",
            country=country,
        )

    parts = [p.strip() for p in clean.split(",") if p.strip()]
    if len(parts) >= 2:
        city = parts[0]
        state = ", ".join(parts[1:])
        return Location(city=city, state=state, country=country)
    elif len(parts) == 1:
        return Location(city=parts[0], country=country)

    return Location(country=country)
