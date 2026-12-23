# test_fleet_report.py
import pytest

import config_loader
import fleet_report
from fleet_report import car_wear, fleet_summary

SAMPLE = [
    {"id": "VOS-4471", "odometer": 14900, "last_service_km": 0},
    {"id": "VOS-2210", "odometer": 48400, "last_service_km": 45000},
]


def test_summary_counts_due_cars():
    # Only VOS-4471 is nearly worn, so exactly one car is due.
    assert fleet_summary(SAMPLE)["due"] == 1


# --- regression tests ---

def test_summary_does_not_crash_when_a_car_has_no_reading():
    # Like VOS-7788 in fleet_sample.json: no "last_service_km".
    fleet = SAMPLE + [{"id": "VOS-7788", "odometer": 92000}]
    summary = fleet_summary(fleet)
    assert summary["count"] == 3
    assert summary["due"] == 1          # the car with no reading is not flagged


def test_car_wear_is_none_without_a_reading():
    assert car_wear({"id": "VOS-7788", "odometer": 92000}) is None


def test_car_wear_with_a_reading():
    assert car_wear(SAMPLE[0]) == pytest.approx(99.33, abs=0.01)


def test_average_wear_is_not_floored():
    fleet = [
        {"id": "A", "odometer": 14900, "last_service_km": 0},
        {"id": "B", "odometer": 3000, "last_service_km": 0},
    ]
    assert fleet_summary(fleet)["average_wear"] == pytest.approx(59.67, abs=0.01)


def test_average_wear_ignores_cars_without_a_reading():
    fleet = [
        {"id": "A", "odometer": 14900, "last_service_km": 0},
        {"id": "B", "odometer": 3000, "last_service_km": 0},
        {"id": "C", "odometer": 92000},
    ]
    assert fleet_summary(fleet)["average_wear"] == pytest.approx(59.67, abs=0.01)


def test_average_wear_with_no_readings_at_all_is_zero():
    summary = fleet_summary([{"id": "C", "odometer": 92000}])
    assert summary == {"count": 1, "due": 0, "average_wear": 0.0}


def test_empty_fleet_does_not_divide_by_zero():
    assert fleet_summary([]) == {"count": 0, "due": 0, "average_wear": 0.0}


def test_report_shows_average_wear_with_a_decimal(monkeypatch, capsys):
    monkeypatch.setattr(fleet_report, "load_settings", dict)
    monkeypatch.setattr(fleet_report, "flush_log", lambda path: None)
    fleet = [
        {"id": "A", "odometer": 14900, "last_service_km": 0},
        {"id": "B", "odometer": 3000, "last_service_km": 0},
    ]
    fleet_report.print_report(fleet)
    out = capsys.readouterr().out
    assert "Average wear: 59.7%" in out     # was "59%" with %d
    assert "Fleet distance: 11" in out      # 17,900 km is about 11,122.5 miles


# --- review additions ---

def test_car_with_zero_wear_still_counts_in_the_average():
    fleet = [
        {"id": "A", "odometer": 10, "last_service_km": 10},      # exactly 0% worn
        {"id": "B", "odometer": 15000, "last_service_km": 0},    # 100%
    ]
    assert fleet_summary(fleet)["average_wear"] == pytest.approx(50.0)


def test_summary_flags_a_car_at_exactly_80_percent():
    assert fleet_summary([{"id": "A", "odometer": 12000, "last_service_km": 0}])["due"] == 1
    assert fleet_summary([{"id": "A", "odometer": 11999, "last_service_km": 0}])["due"] == 0


def test_overdue_cars_report_wear_above_100_percent():
    assert car_wear({"id": "A", "odometer": 30000, "last_service_km": 0}) == pytest.approx(200.0)


def test_sample_file_end_to_end():
    import json
    from pathlib import Path

    from km_wachter import check_fleet
    fleet = json.loads((Path(__file__).parent / "fleet_sample.json").read_text(encoding="utf-8"))
    summary = fleet_summary(fleet)
    assert summary["count"] == 5 and summary["due"] == 3        # VOS-7788 has no reading
    assert check_fleet(fleet) == ["VOS-4471", "VOS-1902", "VOS-6605"]


def test_report_for_an_empty_fleet(monkeypatch, capsys):
    monkeypatch.setattr(fleet_report, "load_settings", dict)
    monkeypatch.setattr(fleet_report, "flush_log", lambda path: None)
    fleet_report.print_report([])
    out = capsys.readouterr().out
    assert "Fleet: 0 cars" in out and "Due for service: 0" in out
    assert "Average wear: 0.0%" in out and "Fleet distance: 0.0 miles" in out


def test_report_prints_the_exact_distance_in_miles(monkeypatch, capsys):
    monkeypatch.setattr(fleet_report, "load_settings", dict)
    monkeypatch.setattr(fleet_report, "flush_log", lambda path: None)
    fleet_report.print_report([{"id": "A", "odometer": 14900, "last_service_km": 0},
                               {"id": "B", "odometer": 3000, "last_service_km": 0}])
    assert "Fleet distance: 11122.5 miles" in capsys.readouterr().out      # 17,900 km * 0.621371


def test_report_writes_the_title_to_the_log_file(monkeypatch, tmp_path):
    log_path = tmp_path / "report.log"
    monkeypatch.setattr(fleet_report, "load_settings",
                        lambda: {"report_title": "T-1", "log_file": str(log_path)})
    fleet_report.print_report([])
    assert log_path.read_text(encoding="utf-8").strip().endswith("T-1")


# --- debt fixes: skipped cars, invalid odometer, rounding, working directory ---

def quiet_report(monkeypatch, settings=None):
    """Run print_report without touching the real log file."""
    monkeypatch.setattr(fleet_report, "load_settings", lambda: settings or {})
    monkeypatch.setattr(fleet_report, "flush_log", lambda path: None)


BAD_FLEET = [
    {"id": "OK-1", "odometer": 14900, "last_service_km": 0},
    {"id": "NO-LAST", "odometer": 92000},
    {"id": "NO-ODO", "last_service_km": 100},
    {"id": "BACKWARDS", "odometer": 100, "last_service_km": 50000},
    {"id": "TEXT", "odometer": "92000", "last_service_km": 0},
]


def test_car_wear_is_none_for_every_kind_of_unusable_reading():
    for car in BAD_FLEET[1:]:
        assert car_wear(car) is None, car["id"]


def test_skipped_cars_lists_the_ids_of_unusable_cars():
    assert fleet_report.skipped_cars(BAD_FLEET) == ["NO-LAST", "NO-ODO", "BACKWARDS", "TEXT"]


def test_skipped_cars_is_empty_for_a_clean_or_empty_fleet():
    assert fleet_report.skipped_cars(SAMPLE) == []
    assert fleet_report.skipped_cars([]) == []


def test_skipped_cars_copes_with_entries_that_are_not_cars():
    assert fleet_report.skipped_cars([None, {}, "x"]) == ["?", "?", "?"]


def test_summary_survives_missing_and_invalid_readings_and_keeps_its_keys():
    summary = fleet_summary(BAD_FLEET)
    assert set(summary) == {"count", "due", "average_wear"}       # interface unchanged
    assert summary["count"] == 5 and summary["due"] == 1
    assert summary["average_wear"] == pytest.approx(99.33, abs=0.01)


def test_negative_wear_no_longer_drags_the_average_down():
    fleet = [
        {"id": "A", "odometer": 7500, "last_service_km": 0},          # 50%
        {"id": "B", "odometer": 100, "last_service_km": 50000},       # impossible: was -332%
    ]
    assert fleet_summary(fleet)["average_wear"] == pytest.approx(50.0)


def test_report_says_how_many_cars_were_skipped_and_which(monkeypatch, capsys):
    quiet_report(monkeypatch)
    fleet_report.print_report(BAD_FLEET)
    out = capsys.readouterr().out
    assert "Skipped (missing or invalid readings): 4" in out
    assert "Skipped cars: NO-LAST, NO-ODO, BACKWARDS, TEXT" in out
    assert "Fleet: 5 cars" in out and "Due for service: 1" in out


def test_report_prints_zero_skipped_and_no_list_for_a_clean_fleet(monkeypatch, capsys):
    quiet_report(monkeypatch)
    fleet_report.print_report(SAMPLE)
    out = capsys.readouterr().out
    assert "Skipped (missing or invalid readings): 0" in out
    assert "Skipped cars:" not in out


def test_report_shortens_a_long_list_of_skipped_cars(monkeypatch, capsys):
    quiet_report(monkeypatch)
    fleet = [{"id": f"X{i:02d}", "odometer": 1} for i in range(15)]
    fleet_report.print_report(fleet)
    out = capsys.readouterr().out
    assert "Skipped (missing or invalid readings): 15" in out
    assert "X09 ..." in out and "X10" not in out


def test_report_distance_ignores_unusable_odometers_and_does_not_crash(monkeypatch, capsys):
    quiet_report(monkeypatch)
    fleet = [{"id": "A", "odometer": 1000, "last_service_km": 0}, {"id": "B"}, {"id": "C", "odometer": "x"}]
    fleet_report.print_report(fleet)                       # used to raise KeyError on car B
    assert "Fleet distance: 621.4 miles" in capsys.readouterr().out


def test_report_rounds_an_exact_half_up(monkeypatch, capsys):
    # Regression: 109.25 printed as 109.2 (Python rounds an exact half to even).
    import json
    from pathlib import Path
    quiet_report(monkeypatch)
    fleet = json.loads((Path(__file__).parent / "fleet_sample.json").read_text(encoding="utf-8"))
    assert fleet_summary(fleet)["average_wear"] == pytest.approx(109.25)
    fleet_report.print_report(fleet)
    assert "Average wear: 109.3%" in capsys.readouterr().out


def test_report_runs_from_any_working_directory(monkeypatch, tmp_path):
    # Regression: the real settings.cfg was looked up in the current directory.
    import log_util
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fleet_report, "flush_log", lambda path: None)
    fleet_report.print_report(SAMPLE)
    assert log_util.LOG_LINES[0].endswith("Vossberg Mobility - nightly fleet report")


def test_log_file_is_written_next_to_settings_cfg_not_in_the_cwd(monkeypatch, tmp_path):
    settings_dir = tmp_path / "config"
    settings_dir.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(config_loader, "SETTINGS_FILE", str(settings_dir / "settings.cfg"))
    monkeypatch.setattr(fleet_report, "load_settings", lambda: {"report_title": "T-2", "log_file": "night.log"})
    monkeypatch.chdir(elsewhere)
    fleet_report.print_report([])
    assert (settings_dir / "night.log").read_text(encoding="utf-8").strip().endswith("T-2")
    assert list(elsewhere.iterdir()) == []