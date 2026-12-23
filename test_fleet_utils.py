# test_fleet_utils.py
import pytest

from fleet_utils import km_to_miles


def test_100_km_is_about_62_1371_miles():
    # Regression: the factor was 1.609 (inverted), which gave 160.9 miles.
    assert km_to_miles(100) == pytest.approx(62.1371, abs=0.0001)


def test_zero_km_is_zero_miles():
    assert km_to_miles(0) == 0


def test_miles_are_fewer_than_km():
    assert km_to_miles(1000) < 1000


# --- review additions: helpers that nothing calls yet are pinned so a later change cannot break them silently ---

def test_is_due_agrees_with_needs_service_at_the_threshold():
    import km_wachter
    from fleet_utils import is_due
    for km in (0, 11999, 12000, 14900, 15000):
        pct = km_wachter.wear_percent(km, km_wachter.SERVICE_INTERVAL_KM)
        flagged = km_wachter.needs_service({"id": "T", "odometer": km, "last_service_km": 0})
        assert is_due(pct, km_wachter.WARN_AT_PERCENT) is flagged


def test_format_number_has_one_decimal():
    from fleet_utils import format_number
    assert format_number(11122.71) == "11122.7"
    assert format_number(0) == "0.0"


def test_format_percent_is_a_whole_number():
    from fleet_utils import format_percent
    assert format_percent(79.9) == "79%"
    assert format_percent(80) == "80%"


def test_mean():
    from fleet_utils import mean
    assert mean([1, 2]) == 1.5
    assert mean([]) == 0


def test_chunk_list():
    from fleet_utils import chunk_list
    assert chunk_list([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]
    assert chunk_list([], 3) == []


def test_parse_service_date():
    from fleet_utils import parse_service_date
    assert parse_service_date("01.02.2014") == (2014, 2, 1)
    assert parse_service_date("2014-02-01") is None


# --- debt fixes: exact miles factor, half-up rounding, consistent date parsing ---

def test_miles_factor_is_exact_to_the_international_mile():
    from fleet_utils import MILES_PER_KM
    assert MILES_PER_KM == pytest.approx(1 / 1.609344, rel=1e-15)
    assert km_to_miles(1.609344) == pytest.approx(1.0, rel=1e-12)
    assert km_to_miles(100) == pytest.approx(62.1371192, abs=1e-6)


def test_miles_and_km_round_trip():
    assert km_to_miles(42.195) * 1.609344 == pytest.approx(42.195, rel=1e-12)      # a marathon


@pytest.mark.parametrize("value, expected", [
    (109.25, "109.3"),      # exact half goes up (Python's own :.1f gives 109.2)
    (0.25, "0.3"),
    (0.05, "0.1"),
    (2.65, "2.7"),
    (59.666666, "59.7"),
    (59.64, "59.6"),
    (11122.5409, "11122.5"),
    (0, "0.0"),
    (5, "5.0"),
    (-109.25, "-109.3"),
    (99.95, "100.0"),
])
def test_format_number_rounds_halves_up(value, expected):
    from fleet_utils import format_number
    assert format_number(value) == expected


@pytest.mark.parametrize("value, expected", [(float("inf"), "inf"), (float("-inf"), "-inf"), (float("nan"), "nan")])
def test_format_number_does_not_crash_on_non_finite_values(value, expected):
    from fleet_utils import format_number
    assert format_number(value) == expected


@pytest.mark.parametrize("text, expected", [
    ("01.02.2014", (2014, 2, 1)),
    ("1.2.2014", (2014, 2, 1)),
    ("29.02.2016", (2016, 2, 29)),            # leap day
    ("31.12.1999", (1999, 12, 31)),
    ("  05.06.2020  ", (2020, 6, 5)),
])
def test_parse_service_date_accepts_real_dates(text, expected):
    from fleet_utils import parse_service_date
    assert parse_service_date(text) == expected


@pytest.mark.parametrize("text", [
    "31.02.2014", "29.02.2015", "00.01.2014", "01.00.2014", "01.13.2014", "32.01.2014", "01.01.0000",
    "aa.bb.cc", "01.02.abcd", "1.2", "1.2.3.4", "01..2014", "", "   ", "2014-02-01", "01/02/2014",
    "01.02.-2014", "-1.02.2014", "1.5.2014.", "\u0661.\u0662.\u0662\u0660\u0661\u0664",
    None, 20140201, ["01", "02", "2014"], b"01.02.2014",
])
def test_parse_service_date_returns_none_for_anything_invalid_and_never_raises(text):
    # Regression: a wrong part count gave None but non-numeric text raised ValueError.
    from fleet_utils import parse_service_date
    assert parse_service_date(text) is None
