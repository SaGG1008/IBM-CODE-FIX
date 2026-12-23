# fleet_report.py
# Prints the nightly fleet-health summary for Vossberg Mobility.
# Written in 2014. Runs every morning.

from typing import Any

import fleet_utils
from config_loader import get_setting, load_settings, resolve_path
from km_wachter import (
    SERVICE_INTERVAL_KM,
    Car,
    km_since_service,
    needs_service,
    valid_km,
    wear_percent,
)
from log_util import flush_log, log

MAX_SKIPPED_IDS_SHOWN = 10                        # the report lists at most this many skipped car ids


def car_wear(car: Car) -> float | None:
    """Return the car's wear in percent, or None when its readings are missing or invalid."""
    km_since = km_since_service(car)
    if km_since is None:                          # no usable reading: wear is unknown
        return None
    return wear_percent(km_since, SERVICE_INTERVAL_KM)


def skipped_cars(fleet: list[Car]) -> list[str]:
    """Return the ids of cars whose wear cannot be computed (missing or invalid readings).

    These cars are left out of the average and can never be flagged as due, so the report
    must say how many there are; otherwise a car with bad data would just disappear.
    """
    return [
        str(car.get("id", "?")) if isinstance(car, dict) else "?"
        for car in fleet
        if car_wear(car) is None
    ]


def fleet_summary(fleet: list[Car]) -> dict[str, Any]:
    """Count cars, count cars due, and average the wear of cars that have usable readings."""
    total = 0
    measured = 0                                  # cars that have usable readings
    due = 0
    for car in fleet:
        wear = car_wear(car)
        if wear is not None:
            total = total + wear
            measured = measured + 1
        if needs_service(car):
            due = due + 1
    average = total / measured if measured else 0.0   # empty / no readings: 0.0, no ZeroDivisionError
    return {"count": len(fleet), "due": due, "average_wear": average}


def print_report(fleet: list[Car]) -> None:
    """Print the nightly report and write the log file."""
    settings = load_settings()
    log(get_setting(settings, "report_title", "Nightly fleet report"))
    s = fleet_summary(fleet)
    skipped = skipped_cars(fleet)
    print(f"Fleet: {s['count']} cars")
    print(f"Due for service: {s['due']}")
    print(f"Average wear: {fleet_utils.format_number(s['average_wear'])}%")
    print(f"Skipped (missing or invalid readings): {len(skipped)}")
    if skipped:
        shown = ", ".join(skipped[:MAX_SKIPPED_IDS_SHOWN])
        more = " ..." if len(skipped) > MAX_SKIPPED_IDS_SHOWN else ""
        print(f"  Skipped cars: {shown}{more}")
    total_km = 0
    for car in fleet:
        km = valid_km(car.get("odometer")) if isinstance(car, dict) else None
        if km is not None:                        # a car with no usable odometer adds no distance
            total_km = total_km + km
    # Die Partnerwerkstatt in England will die Distanz in Meilen (seit 2015).
    # (The partner garage in England wants the distance in miles, since 2015.)
    print(f"Fleet distance: {fleet_utils.format_number(fleet_utils.km_to_miles(total_km))} miles")
    # The log goes next to settings.cfg, not into whatever folder the job was started from.
    flush_log(str(resolve_path(get_setting(settings, "log_file", "km_wachter.log"))))
