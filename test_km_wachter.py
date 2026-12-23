# test_km_wachter.py
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import km_wachter
from km_wachter import km_since_service, needs_service, valid_km, wear_percent

HERE = Path(__file__).parent


def test_almost_due_car_is_flagged():
    # A car at 14,900 of its 15,000 km window is about 99% worn and MUST be flagged.
    assert needs_service({"id": "VOS-4471", "odometer": 14900, "last_service_km": 0}) is True


def test_missing_reading_is_not_treated_as_zero():
    # A car with NO last-service reading must not be treated as fully worn.
    assert needs_service({"id": "VOS-7788", "odometer": 92000}) is False


# --- regression tests: wear_percent used integer division and floored everything below 100% to 0 ---

@pytest.mark.parametrize("km, expected", [
    (0, 0.0),
    (12000, 80.0),
    (14900, 99.3333),
    (15000, 100.0),
])
def test_wear_percent_boundaries(km, expected):
    assert wear_percent(km, 15000) == pytest.approx(expected, abs=0.001)


def test_wear_at_14900_km_is_about_99_33_percent():
    assert wear_percent(14900, 15000) == pytest.approx(99.33, abs=0.01)


def test_wear_is_not_floored_below_one_interval():
    assert wear_percent(7500, 15000) == pytest.approx(50.0)


def test_rules_are_unchanged():
    assert km_wachter.SERVICE_INTERVAL_KM == 15000
    assert km_wachter.WARN_AT_PERCENT == 80


@pytest.mark.parametrize("odometer, flagged", [
    (0, False),
    (11999, False),     # just under 80%
    (12000, True),      # exactly 80% is flagged
    (14900, True),
    (15000, True),
])
def test_warning_threshold_is_80_percent(odometer, flagged):
    assert needs_service({"id": "T", "odometer": odometer, "last_service_km": 0}) is flagged


def test_missing_reading_is_not_flagged_whatever_the_odometer():
    assert needs_service({"id": "T", "odometer": 0}) is False
    assert needs_service({"id": "T", "odometer": 500000}) is False


def test_zero_reading_is_a_real_reading():
    # last_service_km == 0 is a valid value (new car), not "missing".
    assert needs_service({"id": "T", "odometer": 14900, "last_service_km": 0}) is True


# --- review additions ---

def test_explicit_none_reading_is_treated_as_missing():
    assert needs_service({"id": "T", "odometer": 99999, "last_service_km": None}) is False


def test_check_fleet_returns_and_prints_only_the_due_cars(capsys):
    from km_wachter import check_fleet
    fleet = [
        {"id": "A", "odometer": 14900, "last_service_km": 0},
        {"id": "B", "odometer": 5000, "last_service_km": 0},
        {"id": "C", "odometer": 92000},
    ]
    assert check_fleet(fleet) == ["A"]
    assert capsys.readouterr().out == "SERVICE DUE: A\n"
    assert check_fleet([]) == []


# --- debt fixes: the rules come from settings.cfg only ---

def run_isolated(tmp_path, settings_text, code="import km_wachter as k; print(k.SERVICE_INTERVAL_KM, k.WARN_AT_PERCENT)"):
    """Import km_wachter in a fresh interpreter from a private copy that has its own settings.cfg."""
    for name in ("km_wachter.py", "config_loader.py"):
        shutil.copy(HERE / name, tmp_path / name)
    if settings_text is not None:
        (tmp_path / "settings.cfg").write_text(settings_text, encoding="utf-8")
    return subprocess.run([sys.executable, "-B", "-c", code], cwd=str(tmp_path),
                          capture_output=True, text=True, check=False)


def test_rules_are_read_from_settings_cfg_not_hardcoded(tmp_path):
    result = run_isolated(tmp_path, "service_interval_km = 10000\nwarn_at_percent = 50\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["10000", "50"]


def test_changing_the_rules_in_settings_cfg_changes_what_is_flagged(tmp_path):
    code = ("import km_wachter as k;"
            "print(k.needs_service({'id':'A','odometer':6000,'last_service_km':0}))")
    strict = run_isolated(tmp_path, "service_interval_km = 10000\nwarn_at_percent = 50\n", code)
    relaxed = run_isolated(tmp_path, "service_interval_km = 15000\nwarn_at_percent = 80\n", code)
    assert strict.stdout.strip() == "True" and relaxed.stdout.strip() == "False"


def test_the_rule_numbers_are_not_written_in_km_wachter_source():
    source = (HERE / "km_wachter.py").read_text(encoding="utf-8")
    assert not re.search(r"\b15000\b|\b80\b", source)


@pytest.mark.parametrize("settings_text, expected_error", [
    ("warn_at_percent = 80\n", "required setting 'service_interval_km' is missing"),
    ("service_interval_km = 15000\n", "required setting 'warn_at_percent' is missing"),
    ("service_interval_km = abc\nwarn_at_percent = 80\n", "must be a whole number"),
    ("service_interval_km = 0\nwarn_at_percent = 80\n", "must be at least 1"),
    ("service_interval_km = 15000\nwarn_at_precent = 80\n", "did you mean 'warn_at_percent'"),
    (None, "settings file not found"),
])
def test_a_bad_or_missing_settings_file_stops_the_import_loudly(tmp_path, settings_text, expected_error):
    result = run_isolated(tmp_path, settings_text)
    assert result.returncode != 0
    assert expected_error in result.stderr


def test_import_works_from_any_working_directory(tmp_path):
    code = f"import sys; sys.path.insert(0, {str(HERE)!r}); import km_wachter as k; print(k.SERVICE_INTERVAL_KM, k.WARN_AT_PERCENT)"
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(tmp_path),
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["15000", "80"]


# --- debt fixes: reading validation ---

@pytest.mark.parametrize("value, expected", [(0, 0), (5, 5), (5.5, 5.5), (123456, 123456)])
def test_valid_km_accepts_real_non_negative_numbers(value, expected):
    assert valid_km(value) == expected


@pytest.mark.parametrize("value", [None, "5", "", True, False, -1, -0.5, float("nan"),
                                   float("inf"), float("-inf"), [], {}, (1,)])
def test_valid_km_rejects_everything_else(value):
    assert valid_km(value) is None


def test_km_since_service_of_a_normal_car():
    assert km_since_service({"odometer": 14900, "last_service_km": 0}) == 14900
    assert km_since_service({"odometer": 48400, "last_service_km": 45000}) == 3400


def test_km_since_service_is_zero_when_odometer_equals_last_service():
    assert km_since_service({"odometer": 5000, "last_service_km": 5000}) == 0


@pytest.mark.parametrize("car", [
    {"odometer": 100, "last_service_km": 50000},       # odometer below the last service: impossible
    {"odometer": 92000},                               # no last-service reading
    {"last_service_km": 100},                          # no odometer reading
    {},
    {"odometer": None, "last_service_km": 0},
    {"odometer": "92000", "last_service_km": 0},       # text, not a number
    {"odometer": 100, "last_service_km": "0"},
    {"odometer": -5, "last_service_km": 0},
    {"odometer": 100, "last_service_km": -5},
    {"odometer": float("nan"), "last_service_km": 0},
    {"odometer": float("inf"), "last_service_km": 0},
    {"odometer": True, "last_service_km": 0},
    None,
    "VOS-1",
    [],
])
def test_unusable_readings_give_none_and_are_never_flagged_or_raise(car):
    assert km_since_service(car) is None
    assert needs_service(car) is False


def test_odometer_below_last_service_is_not_negative_wear():
    # Regression: this used to produce negative wear (and drag the fleet average down).
    car = {"id": "T", "odometer": 100, "last_service_km": 50000}
    assert needs_service(car) is False
    assert km_since_service(car) is None


def test_check_fleet_survives_bad_cars(capsys):
    fleet = [{"id": "A", "odometer": 14900, "last_service_km": 0}, None, {}, {"id": "B", "odometer": 1}]
    assert km_wachter.check_fleet(fleet) == ["A"]


def test_check_fleet_does_not_crash_on_a_due_car_without_an_id(capsys):
    # Regression: car["id"] raised KeyError and stopped the whole nightly check.
    fleet = [{"odometer": 14900, "last_service_km": 0}, {"id": "B", "odometer": 14900, "last_service_km": 0}]
    assert km_wachter.check_fleet(fleet) == ["?", "B"]
    assert "SERVICE DUE: ?" in capsys.readouterr().out