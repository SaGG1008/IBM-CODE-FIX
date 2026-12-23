# fleet_utils.py
# Sammelbecken fuer Helfer seit 2013. Vieles hier wird nicht mehr gebraucht -- wir trauen uns
# nur nicht, es zu loeschen. (Catch-all helpers since 2013. Much of this is unused -- we just
# never dared to delete anything.)

import math
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

# The international mile is defined as exactly 1.609344 km, so 1 km = 1 / 1.609344 miles.
# (The old value 1.609 was km per mile, inverted. The later 0.621371 was right to 6 digits.)
MILES_PER_KM = 1 / 1.609344


def km_to_miles(km: float) -> float:
    """Convert kilometres to miles."""
    # Used by the nightly run for the UK partner report. The old "do not touch" note hid a bug:
    # the factor was inverted, so distances were overstated by about 2.6x. Now corrected.
    return km * MILES_PER_KM


def format_number(value: float) -> str:
    """Format a number with one decimal place, rounding halves up (109.25 -> '109.3').

    Python's own f"{value:.1f}" rounds an exact half to the even digit (109.25 -> '109.2'),
    which reads as a rounding error on a report.
    """
    if not math.isfinite(value):
        return f"{value:.1f}"
    return str(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def format_percent(value: float) -> str:
    """Format a percentage as a whole number (truncated, as before)."""
    return f"{int(value)}%"


def mean(values: Iterable[float]) -> float:
    """Return the average of values, or 0 for an empty input."""
    # Es gibt statistics.mean seit Python 3.4. Das hier ist aelter.
    # (statistics.mean has existed since Python 3.4. This is older.)
    total = 0
    count = 0
    for v in values:
        total = total + v
        count = count + 1
    if count == 0:
        return 0
    return total / count


def is_due(pct: float, threshold: float) -> bool:
    """Return True when pct has reached the threshold."""
    # Duplikat der Logik in km_wachter.needs_service. Beide pruefen "erreicht oder darueber" (>=).
    # (A duplicate of the comparison in km_wachter.needs_service. Both test "reached or above" (>=).)
    return pct >= threshold


def parse_service_date(text: str) -> tuple[int, int, int] | None:
    """Parse 'DD.MM.YYYY' into (year, month, day).

    Returns None for anything that is not a real calendar date: wrong number of parts,
    non-numeric parts, impossible dates such as 31.02.2014, or input that is not text.
    (It used to return None for a wrong part count but raise ValueError for bad numbers.)
    """
    # Wurde fuer das alte Werkstatt-Formular gebraucht (2014). Das Formular gibt es nicht mehr.
    # (Was needed for the old garage form, 2014. The form no longer exists.)
    if not isinstance(text, str):
        return None
    parts = text.strip().split(".")
    if len(parts) != 3 or not all(p.strip().isascii() and p.strip().isdigit() for p in parts):
        return None
    day, month, year = (int(p) for p in parts)
    try:
        date(year, month, day)                      # rejects 31.02., month 13, year 0 ...
    except ValueError:
        return None
    return (year, month, day)


def chunk_list(items: list[Any], size: int) -> list[list[Any]]:
    """Split items into lists of at most size elements."""
    # Von Stack Overflow kopiert (2013). Wird nirgends mehr aufgerufen.
    # (Copied from Stack Overflow in 2013. No longer called from anywhere.)
    chunks = []
    current = []
    for item in items:
        current.append(item)
        if len(current) == size:
            chunks.append(current)
            current = []
    if len(current) > 0:
        chunks.append(current)
    return chunks
