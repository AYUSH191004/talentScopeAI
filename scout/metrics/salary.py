"""Turn messy advertised pay into annual figures in one currency, then summarise."""
import statistics
from typing import Callable

import httpx

from ..schemas import Posting

PER_YEAR = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}

# Plausible (annual, monthly, hourly) ranges in local currency. Deliberately wide:
# they only separate periods and reject obvious junk.
RANGES = {
    "USD": ((15_000, 700_000), (1_200, 50_000), (7, 300)),
    "GBP": ((12_000, 500_000), (1_000, 40_000), (6, 250)),
    "EUR": ((12_000, 500_000), (900, 40_000), (6, 250)),
    "INR": ((100_000, 30_000_000), (8_000, 2_000_000), (50, 8_000)),
}
# Rough local-units-per-USD, used only to scale the USD ranges for other currencies.
SCALE = {"AUD": 1.5, "BRL": 5.5, "CAD": 1.4, "CHF": 0.9, "MXN": 18, "NZD": 1.7,
         "PLN": 4, "SGD": 1.35, "ZAR": 18}


def _ranges(currency: str):
    if currency in RANGES:
        return RANGES[currency]
    scale = SCALE.get(currency, 1)
    return tuple((low * scale, high * scale) for low, high in RANGES["USD"])


def annualise(value: float, hint: str, currency: str) -> float | None:
    """Annual equivalent, or None when the period cannot be worked out."""
    annual, monthly, hourly = _ranges(currency)

    def fits(x, bounds):
        return bounds[0] <= x <= bounds[1]

    if fits(value, annual):  # job boards often annualise already
        return value
    if hint in PER_YEAR and hint != "year":
        scaled = value * PER_YEAR[hint]
        return scaled if fits(scaled, annual) else None
    if fits(value, hourly) and not fits(value, monthly):
        return value * PER_YEAR["hour"]
    if fits(value, monthly) and not fits(value, hourly):
        return value * PER_YEAR["month"]
    return None


def salary_points(postings: list[Posting], hints: dict[str, str], currency: str):
    """Return ([(posting_id, annual midpoint)], counts of what was left out)."""
    points, skipped = [], {"no_salary": 0, "predicted": 0, "ambiguous": 0}
    for p in postings:
        stated = [v for v in (p.salary_min, p.salary_max) if v]
        if not stated:
            skipped["no_salary"] += 1
        elif p.salary_predicted:  # Adzuna's estimate, not the employer's offer
            skipped["predicted"] += 1
        else:
            annual = [annualise(v, hints.get(p.id, "unknown"), currency) for v in stated]
            if any(v is None for v in annual):
                skipped["ambiguous"] += 1
            else:
                points.append((p.id, sum(annual) / len(annual)))
    return points, skipped


def trim_outliers(points: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Tukey fences; needs a few points to mean anything."""
    if len(points) < 8:
        return points
    q1, _, q3 = statistics.quantiles([v for _, v in points], n=4, method="inclusive")
    low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    return [(i, v) for i, v in points if low <= v <= high]


def band(values: list[float]) -> dict[str, float]:
    p25, median, p75 = statistics.quantiles(values, n=4, method="inclusive")
    return {"p25": round(p25), "median": round(median), "p75": round(p75)}


def fetch_rate(source: str, target: str) -> tuple[float, str] | None:
    """(rate, date) from the public Frankfurter service, or None on any failure."""
    try:
        response = httpx.get("https://api.frankfurter.dev/v1/latest",
                             params={"base": source, "symbols": target}, timeout=10)
        response.raise_for_status()
        data = response.json()
        return float(data["rates"][target]), data["date"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None


RateProvider = Callable[[str, str], "tuple[float, str] | None"]
