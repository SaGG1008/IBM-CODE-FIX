# km_wachter.py
# KM-Waechter decides when a Vossberg Mobility car needs a service.
# Written in 2013.

import math
from typing import Any

from config_loader import SETTINGS_FILE, load_settings, require_int

Car = dict[str, Any]

# The two maintenance rules live in settings.cfg only ("do not change without sign-off from Fleet
# Ops"). They used to be copied into this file as well, and nobody knew which copy won. They are
# read once, when this module is imported; a missing or invalid value stops the import loudly.
_RULES = load_settings(SETTINGS_FILE)
SERVICE_INTERVAL_KM: int = require_int(_RULES, "service_interval_km")
WARN_AT_PERCENT: int = require_int(_RULES, "warn_at_percent")


def valid_km(value: Any) -> float | None:
    """Return value as a distance in km, or None if it is not a usable reading.

    Usable means a real, finite, non-negative number. Booleans, text, NaN, infinity and
    negative numbers are rejected, because they would silently give nonsense wear figures.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def km_since_service(car: Car) -> float | None:
    """Return the km driven since the last service, or None if the readings are unusable.

    None means: no last-service reading, no odometer, a non-numeric or negative value, or an
    odometer below the last-service reading (the odometer cannot run backwards).
    """
    if not isinstance(car, dict):
        return None
    odometer = valid_km(car.get("odometer"))
    last = valid_km(car.get("last_service_km"))
    if odometer is None or last is None or odometer < last:
        return None
    return odometer - last


def wear_percent(km_since_service: float, interval: float) -> float:
    """Return how much of the service interval is used up, as a percentage (true division)."""
    return km_since_service * 100 / interval   # e.g. 14900 km -> 99.33


def needs_service(car: Car) -> bool:
    """Return True when the car has used up WARN_AT_PERCENT or more of its interval.

    A car whose readings are unusable (see km_since_service) is not flagged: nothing can be
    said about it. fleet_report counts and reports such cars separately.
    """
    km_since = km_since_service(car)
    if km_since is None:                   # cannot tell, so do not flag
        return False
    pct = wear_percent(km_since, SERVICE_INTERVAL_KM)
    return pct >= WARN_AT_PERCENT


def check_fleet(fleet: list[Car]) -> list[str]:
    """Print and return the ids of all cars that are due for service ("?" if a car has no id)."""
    flagged = []
    for car in fleet:
        if needs_service(car):
            car_id = car.get("id", "?")
            flagged.append(car_id)
            print(f"SERVICE DUE: {car_id}")
    return flagged
