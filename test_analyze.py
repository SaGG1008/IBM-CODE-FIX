# test_analyze.py
import math
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

import analyze
import km_wachter
from analyze import AnalysisError

HERE = Path(__file__).parent
REAL_CSV = HERE / "fleet_history.csv"


# --- helpers -----------------------------------------------------------------------------------

def make_history(n_broke=10, n_ok=30):
    """A small made-up history where only km_since_service separates the two groups.

    odometer_km has exactly the same values in both groups, so it can carry no signal.
    """
    base_odometer = [30000 + 997 * i for i in range(n_broke)]
    rows = []
    for i in range(n_broke):
        rows.append({"car_id": f"B{i:02d}", "odometer_km": base_odometer[i],
                     "km_since_service": 11000 + 300 * i, "broke_down": 1})
    for i in range(n_ok):
        rows.append({"car_id": f"O{i:02d}", "odometer_km": base_odometer[i % n_broke],
                     "km_since_service": 2000 + 300 * i, "broke_down": 0})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def real():
    """The shipped history, loaded, modelled, scored and ranked once."""
    df, notes = analyze.load_history(REAL_CSV)
    model = analyze.build_model(df)
    ranked = analyze.rank_cars(analyze.score_cars(df, model))
    return df, notes, model, ranked


# --- the shipped data: what the analysis must conclude -------------------------------------------

def test_real_history_loads_cleanly(real):
    df, notes, _, _ = real
    assert len(df) == 120 and int(df["broke_down"].sum()) == 26
    assert notes == []


def test_total_mileage_and_age_do_not_separate_the_groups(real):
    # The brief warns that "older, higher-mileage cars break down" is the obvious wrong answer.
    _, _, model, _ = real
    table = model.comparison.set_index("column")
    for column in ("odometer_km", "age_years"):
        assert not table.loc[column, "separates"], column
        assert abs(table.loc[column, "effect"]) < 0.05
        assert column not in model.weights


def test_distance_since_service_and_daily_use_are_the_signal(real):
    _, _, model, _ = real
    table = model.comparison.set_index("column")
    assert set(model.weights) == {"km_since_service", "avg_daily_km"}
    assert table.loc["km_since_service", "effect"] == pytest.approx(1.06, abs=0.01)
    assert table.loc["avg_daily_km", "effect"] == pytest.approx(0.63, abs=0.01)
    assert abs(model.weights["km_since_service"]) > abs(model.weights["avg_daily_km"])
    assert all(w > 0 for w in model.weights.values())      # more of either means more risk


def test_load_factor_is_left_out_because_it_repeats_avg_daily_km(real):
    _, _, model, _ = real
    assert model.comparison.set_index("column").loc["load_factor", "separates"]
    assert model.redundant == {"load_factor": "avg_daily_km"}
    assert "load_factor" not in model.weights


def test_the_summary_at_the_top_of_analyze_py_matches_the_computed_numbers(real):
    df, _, model, _ = real
    lines = (HERE / "analyze.py").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("# SUMMARY 1/2") and lines[1].startswith("# SUMMARY 2/2")
    assert lines[2].strip() == "#"                      # exactly two summary lines
    text = " ".join(lines[:2])
    table = model.comparison.set_index("column")
    for column, row in table.iterrows():
        assert column in text
        assert f"d={row['effect']:.2f}" in text, column
    assert f"{table.loc['km_since_service', 'mean_broke_down']:,.0f}" in text
    assert f"{table.loc['km_since_service', 'mean_ok']:,.0f}" in text
    r = df["avg_daily_km"].corr(df["load_factor"])
    assert f"r={r:.2f}" in text


def test_every_car_gets_a_score_between_0_and_100(real):
    df, _, _, ranked = real
    assert len(ranked) == len(df)
    assert ranked["risk_score"].between(0, 100).all()
    assert set(ranked["car_id"]) == set(df["car_id"])


def test_cars_are_ranked_highest_risk_first(real):
    _, _, _, ranked = real
    assert ranked["risk_score"].is_monotonic_decreasing
    assert list(ranked["rank"]) == list(range(1, 121))


def test_the_score_actually_predicts_breakdowns_on_the_shipped_data(real):
    _, _, _, ranked = real
    assert analyze.score_quality(ranked) > 0.8
    top, bottom = ranked.head(30), ranked.tail(30)
    assert top["broke_down"].sum() > bottom["broke_down"].sum()


def test_wear_and_rule_columns_agree_with_km_wachter(real):
    _, _, _, ranked = real
    for _, car in ranked.iterrows():
        as_car = {"id": car["car_id"], "odometer": car["km_since_service"], "last_service_km": 0}
        assert bool(car["rule_flagged"]) is km_wachter.needs_service(as_car)
        assert car["wear_percent"] == pytest.approx(
            km_wachter.wear_percent(car["km_since_service"], km_wachter.SERVICE_INTERVAL_KM))


def test_some_risky_cars_are_not_yet_flagged_by_the_80_percent_rule(real):
    # This is the point of the analysis: warn before the rule would.
    _, _, _, ranked = real
    early = ranked[~ranked["rule_flagged"]].head(10)
    assert len(early) == 10 and (early["risk_score"] > 55).all()


# --- scoring behaviour ---------------------------------------------------------------------------

def test_a_car_at_the_fleet_average_scores_50():
    df = make_history()
    model = analyze.build_model(df)
    average = pd.DataFrame([{col: df[col].mean() for col in model.weights}])
    assert analyze.score_cars(average, model)["risk_score"].iloc[0] == pytest.approx(50.0)


def test_more_km_since_service_means_more_risk():
    df = make_history()
    model = analyze.build_model(df)
    cars = pd.DataFrame({"km_since_service": [1000, 5000, 9000, 13000, 15000]})
    scores = analyze.score_cars(cars, model)["risk_score"].tolist()
    assert scores == sorted(scores) and len(set(scores)) == 5


def test_extreme_values_are_capped_at_0_and_100():
    df = make_history()
    model = analyze.build_model(df)
    cars = pd.DataFrame({"km_since_service": [-10**9, 10**9]})
    low, high = analyze.score_cars(cars, model)["risk_score"].tolist()
    assert low == 0.0 and high == 100.0


def test_a_missing_value_counts_as_average_and_is_reported():
    df = make_history()
    model = analyze.build_model(df)
    cars = pd.DataFrame({"car_id": ["A", "B"], "km_since_service": [None, 15000]})
    scored = analyze.score_cars(cars, model)
    assert scored["risk_score"].iloc[0] == pytest.approx(50.0)
    assert scored["inputs_missing"].tolist() == [1, 0]


def test_non_numeric_and_infinite_inputs_are_treated_as_missing():
    df = make_history()
    model = analyze.build_model(df)
    cars = pd.DataFrame({"km_since_service": ["abc", float("inf"), float("-inf")]})
    scored = analyze.score_cars(cars, model)
    assert scored["risk_score"].tolist() == [50.0, 50.0, 50.0]
    assert scored["inputs_missing"].tolist() == [1, 1, 1]


def test_scoring_needs_the_columns_the_model_was_built_on():
    model = analyze.build_model(make_history())
    with pytest.raises(AnalysisError, match="missing from the data.*km_since_service"):
        analyze.score_cars(pd.DataFrame({"odometer_km": [1]}), model)


def test_new_cars_without_an_outcome_can_be_scored():
    model = analyze.build_model(make_history())
    scored = analyze.score_cars(pd.DataFrame({"car_id": ["N1"], "km_since_service": [14000]}), model)
    assert 50 < scored["risk_score"].iloc[0] <= 100
    assert analyze.score_quality(scored) is None


def test_scoring_an_empty_table_gives_an_empty_table():
    model = analyze.build_model(make_history())
    scored = analyze.score_cars(pd.DataFrame({"km_since_service": []}), model)
    assert scored.empty and analyze.rank_cars(scored).empty
    assert "rank" in analyze.rank_cars(scored).columns


def test_zero_spread_column_gives_a_neutral_score_not_a_division_error():
    df = make_history()
    model = analyze.build_model(df)
    frozen = analyze.RiskModel(model.comparison, model.weights, model.means,
                               {c: 0.0 for c in model.stds}, model.redundant)
    scored = analyze.score_cars(pd.DataFrame({"km_since_service": [1, 10**6]}), frozen)
    assert scored["risk_score"].tolist() == [50.0, 50.0]


def test_ties_are_ranked_by_car_id():
    scored = pd.DataFrame({"car_id": ["C", "A", "B"], "risk_score": [70.0, 70.0, 90.0]})
    assert analyze.rank_cars(scored)["car_id"].tolist() == ["B", "A", "C"]


def test_ranking_works_without_a_car_id_column():
    ranked = analyze.rank_cars(pd.DataFrame({"risk_score": [10.0, 30.0, 20.0]}))
    assert ranked["risk_score"].tolist() == [30.0, 20.0, 10.0]
    assert ranked["rank"].tolist() == [1, 2, 3]


# --- choosing the columns ------------------------------------------------------------------------

def test_synthetic_data_picks_only_the_column_that_separates():
    model = analyze.build_model(make_history())
    assert list(model.weights) == ["km_since_service"]
    assert model.redundant == {}
    table = model.comparison.set_index("column")
    assert not table.loc["odometer_km", "separates"]
    assert abs(table.loc["odometer_km", "effect"]) < 0.05


def test_two_columns_saying_the_same_thing_count_once():
    df = make_history()
    df["km_since_service_in_miles"] = df["km_since_service"] * 0.621371
    model = analyze.build_model(df)
    assert len(model.weights) == 1
    assert len(model.redundant) == 1
    assert set(model.weights) | set(model.redundant) == {"km_since_service", "km_since_service_in_miles"}


def test_a_column_that_points_the_other_way_gets_a_negative_weight_and_lowers_risk():
    df = make_history()
    df["fuel_economy"] = 100 - df["km_since_service"] / 200 + (df.index % 3)
    df = df.drop(columns="km_since_service")
    model = analyze.build_model(df)
    assert model.weights["fuel_economy"] < 0
    cars = pd.DataFrame({"fuel_economy": [df["fuel_economy"].min(), df["fuel_economy"].max()]})
    low_fuel_economy, high_fuel_economy = analyze.score_cars(cars, model)["risk_score"].tolist()
    assert low_fuel_economy > high_fuel_economy


def test_a_perfectly_separating_column_has_a_capped_effect_not_infinity():
    df = pd.DataFrame({"broke_down": [1, 1, 0, 0], "x": [10.0, 10.0, 1.0, 1.0]})
    model = analyze.build_model(df)
    assert model.weights == {"x": analyze.MAX_EFFECT}


def test_a_constant_column_has_no_effect():
    df = make_history()
    df["always_5"] = 5
    effect = analyze.compare_groups(df).set_index("column").loc["always_5"]
    assert effect["effect"] == 0.0 and not effect["separates"]


def test_no_separating_column_is_a_clear_error():
    df = pd.DataFrame({"broke_down": [1, 0, 1, 0, 1, 0], "x": [1.0, 1.0, 2.0, 2.0, 3.0, 3.0]})
    with pytest.raises(AnalysisError, match="no column separates"):
        analyze.build_model(df)


def test_the_bar_for_separating_is_higher_with_fewer_cars():
    # The same difference that counts with 120 cars is just chance with 4 (2 + 2).
    few = pd.DataFrame({"broke_down": [1, 1, 0, 0], "x": [3.0, 5.0, 2.0, 4.0]})
    assert not analyze.compare_groups(few).loc[0, "separates"]
    assert analyze.compare_groups(few).loc[0, "needed"] > analyze.compare_groups(make_history()).loc[0, "needed"]


# --- bad data: nothing crashes, everything is explained ------------------------------------------

def test_an_empty_table_is_a_clear_error():
    with pytest.raises(AnalysisError, match="no usable rows"):
        analyze.build_model(pd.DataFrame(columns=["broke_down", "x"]))


def test_a_header_only_csv_is_a_clear_error(tmp_path):
    path = tmp_path / "h.csv"
    path.write_text("car_id,odometer_km,broke_down\n", encoding="utf-8")
    df, _ = analyze.load_history(path)
    with pytest.raises(AnalysisError, match="no usable rows"):
        analyze.build_model(df)


@pytest.mark.parametrize("outcomes, message", [
    ([1, 1, 1, 1], "have 4 and 0"),
    ([0, 0, 0, 0], "have 0 and 4"),
    ([1, 0, 0, 0], "have 1 and 3"),
])
def test_both_outcomes_are_needed_to_compare(outcomes, message):
    df = pd.DataFrame({"broke_down": outcomes, "x": [1.0, 2.0, 3.0, 4.0]})
    with pytest.raises(AnalysisError, match=message):
        analyze.build_model(df)


def test_missing_outcome_column_is_a_clear_error():
    with pytest.raises(AnalysisError, match="no 'broke_down' column"):
        analyze.clean_history(pd.DataFrame({"x": [1, 2]}))


def test_rows_with_an_invalid_outcome_are_dropped_and_reported():
    raw = make_history()
    raw["broke_down"] = raw["broke_down"].astype(object)
    raw.loc[0, "broke_down"] = "maybe"
    raw.loc[1, "broke_down"] = 2
    raw.loc[2, "broke_down"] = None
    df, notes = analyze.clean_history(raw)
    assert len(df) == len(raw) - 3
    assert any("3 row(s) dropped: broke_down is not 0 or 1" in n for n in notes)


def test_repeated_car_ids_are_dropped_and_reported():
    raw = pd.concat([make_history(), make_history().head(2)], ignore_index=True)
    df, notes = analyze.clean_history(raw)
    assert len(df) == 40
    assert any("2 row(s) dropped: repeated car_id" in n for n in notes)


def test_non_numeric_and_infinite_values_become_missing_and_are_reported():
    raw = make_history()
    raw["km_since_service"] = raw["km_since_service"].astype(object)
    raw.loc[0, "km_since_service"] = "n/a"
    raw.loc[1, "km_since_service"] = float("inf")
    df, notes = analyze.clean_history(raw)
    assert df["km_since_service"].isna().sum() == 2
    assert any("non-numeric value(s) in 'km_since_service'" in n for n in notes)
    assert analyze.build_model(df).weights                  # still analysable


def test_a_column_with_no_numbers_is_ignored_and_reported():
    raw = make_history()
    raw["notes"] = "free text"
    df, notes = analyze.clean_history(raw)
    assert "notes" not in df.columns
    assert any("column 'notes' ignored" in n for n in notes)


def test_missing_values_do_not_break_the_comparison():
    raw = make_history()
    raw.loc[[0, 5, 12, 33], "km_since_service"] = None
    df, _ = analyze.clean_history(raw)
    model = analyze.build_model(df)
    assert "km_since_service" in model.weights
    ranked = analyze.rank_cars(analyze.score_cars(df, model))
    assert ranked["inputs_missing"].sum() == 4 and len(ranked) == 40


def test_clean_history_does_not_change_the_table_it_was_given():
    raw = make_history()
    before = raw.copy()
    analyze.clean_history(raw)
    pd.testing.assert_frame_equal(raw, before)


# --- loading files -------------------------------------------------------------------------------

def test_missing_history_file_is_a_clear_error(tmp_path):
    with pytest.raises(AnalysisError, match="history file not found"):
        analyze.load_history(tmp_path / "nope.csv")


def test_empty_history_file_is_a_clear_error(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")
    with pytest.raises(AnalysisError, match="history file is empty"):
        analyze.load_history(path)


def test_a_directory_instead_of_a_file_is_a_clear_error(tmp_path):
    with pytest.raises(AnalysisError, match="cannot read history file"):
        analyze.load_history(tmp_path)


def test_binary_garbage_is_a_clear_error(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_bytes(b"\xff\xfe\x00\x01\xff" * 50)
    with pytest.raises(AnalysisError):
        analyze.load_history(path)


def test_a_csv_without_the_outcome_column_is_a_clear_error(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("car_id,odometer_km\nA,1\n", encoding="utf-8")
    with pytest.raises(AnalysisError, match="no 'broke_down' column"):
        analyze.load_history(path)


def test_the_default_history_file_comes_from_settings_cfg_whatever_the_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = analyze.default_history_path()
    assert path.is_absolute() and path == REAL_CSV.resolve()
    assert len(analyze.load_history()[0]) == 120


# --- score quality -------------------------------------------------------------------------------

@pytest.mark.parametrize("scores, outcomes, expected", [
    ([10, 20, 80, 90], [0, 0, 1, 1], 1.0),
    ([10, 20, 80, 90], [1, 1, 0, 0], 0.0),
    ([50, 50, 50, 50], [0, 0, 1, 1], 0.5),
    ([10, 80, 20, 90], [0, 1, 0, 1], 1.0),
])
def test_score_quality(scores, outcomes, expected):
    scored = pd.DataFrame({"risk_score": scores, "broke_down": outcomes})
    assert analyze.score_quality(scored) == pytest.approx(expected)


@pytest.mark.parametrize("outcomes", [[1, 1, 1], [0, 0, 0]])
def test_score_quality_is_none_when_one_outcome_is_missing(outcomes):
    assert analyze.score_quality(pd.DataFrame({"risk_score": [1, 2, 3], "broke_down": outcomes})) is None


# --- the printed report and the command line ----------------------------------------------------

def test_report_contains_every_section(real):
    _, _, model, ranked = real
    report = analyze.build_report(ranked, model, ["a data note"])
    assert report.startswith("Breakdown-risk analysis")
    assert "NOTE: a data note" in report
    assert "120 cars, 26 of them broke down." in report
    assert "USED" in report and "same signal as avg_daily_km" in report and "no difference" in report
    assert "Cars ranked by risk, highest first:" in report
    assert "in-sample, so optimistic" in report
    assert "NOT flagged yet" in report
    assert report.index("Which columns separate") < report.index("Cars ranked by risk")


def test_report_ranks_the_riskiest_car_first(real):
    _, _, model, ranked = real
    report = analyze.build_report(ranked, model, [])
    first_row = next(line for line in report.splitlines() if line.strip().startswith("1 "))
    assert ranked.loc[0, "car_id"] in first_row


def test_report_says_none_when_the_rule_already_flags_every_risky_car():
    df = make_history()
    df["km_since_service"] = 14000           # every car beyond 80%: the rule flags them all
    df.loc[:9, "km_since_service"] = 14500
    model = analyze.RiskModel(analyze.compare_groups(make_history()), {"km_since_service": 1.0},
                              {"km_since_service": 14000.0}, {"km_since_service": 500.0}, {})
    ranked = analyze.rank_cars(analyze.score_cars(df, model))
    assert ranked["rule_flagged"].all()
    assert "  none" in analyze.build_report(ranked, model, [])


def test_report_without_the_km_since_service_column_still_works():
    df = make_history().rename(columns={"km_since_service": "wear_proxy"})
    model = analyze.build_model(df)
    ranked = analyze.rank_cars(analyze.score_cars(df, model))
    report = analyze.build_report(ranked, model, [])
    assert "NOT flagged yet" not in report and "Cars ranked by risk" in report


def test_main_prints_the_report_and_returns_0(capsys):
    assert analyze.main([str(REAL_CSV)]) == 0
    out = capsys.readouterr().out
    assert "Breakdown-risk analysis" in out and "VOS-1728" in out


def test_main_uses_the_default_file_when_given_no_arguments(capsys):
    assert analyze.main([]) == 0
    assert "120 cars, 26 of them broke down." in capsys.readouterr().out


def test_main_reports_a_missing_file_and_returns_1(capsys, tmp_path):
    assert analyze.main([str(tmp_path / "nope.csv")]) == 1
    captured = capsys.readouterr()
    assert "analysis failed: history file not found" in captured.err and captured.out == ""


def test_main_reports_unusable_data_and_returns_1(capsys, tmp_path):
    path = tmp_path / "one_class.csv"
    path.write_text("car_id,km_since_service,broke_down\nA,1,0\nB,2,0\nC,3,0\n", encoding="utf-8")
    assert analyze.main([str(path)]) == 1
    assert "need at least 2 cars that broke down" in capsys.readouterr().err


def test_main_reports_a_bad_settings_file_and_returns_1(capsys, monkeypatch, tmp_path):
    bad = tmp_path / "settings.cfg"
    bad.write_text("history_file = x.csv\nwarn_at_precent = 80\n", encoding="utf-8")
    monkeypatch.setattr(analyze, "SETTINGS_FILE", str(bad))
    monkeypatch.setattr("config_loader.SETTINGS_FILE", str(bad))
    assert analyze.main([]) == 1
    assert "unknown setting 'warn_at_precent'" in capsys.readouterr().err


def run_script(*args, cwd):
    return subprocess.run([sys.executable, "-B", str(HERE / "analyze.py"), *args], cwd=str(cwd),
                          capture_output=True, text=True, check=False)


def test_script_runs_from_any_directory(tmp_path):
    result = run_script(cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Breakdown-risk analysis" in result.stdout and "VOS-1728" in result.stdout


def test_script_exit_code_is_1_for_a_missing_file(tmp_path):
    result = run_script("missing.csv", cwd=tmp_path)
    assert result.returncode == 1 and "history file not found" in result.stderr
    assert "Traceback" not in result.stderr


def test_importing_analyze_prints_nothing_and_reads_nothing():
    code = f"import sys; sys.path.insert(0, {str(HERE)!r}); import analyze"
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=False)
    assert result.returncode == 0 and result.stdout == "" and result.stderr == ""


def test_the_risk_scores_are_deterministic(real):
    df, _, model, ranked = real
    again = analyze.rank_cars(analyze.score_cars(df, model))
    pd.testing.assert_frame_equal(ranked, again)
    assert not any(math.isnan(v) for v in ranked["risk_score"])


# --- cross-validated quality: the score checked on cars the model was not built from -----------

def test_cross_validated_quality_on_the_real_data_is_good_but_below_the_in_sample_figure(real):
    df, _, _, ranked = real
    held_out = analyze.cross_validated_quality(df)
    assert held_out is not None
    assert 0.75 < held_out < analyze.score_quality(ranked)      # still useful, and honestly lower


def test_cross_validated_quality_is_repeatable_and_leaves_the_data_alone(real):
    df, _, _, _ = real
    before = df.copy()
    assert analyze.cross_validated_quality(df) == analyze.cross_validated_quality(df)
    pd.testing.assert_frame_equal(df, before)


def test_cross_validated_quality_is_high_when_one_column_separates_cleanly():
    assert analyze.cross_validated_quality(make_history()) > 0.95


def test_cross_validated_quality_is_none_when_there_are_too_few_cars_of_one_kind():
    assert analyze.cross_validated_quality(make_history(n_broke=1, n_ok=10)) is None


def test_cross_validated_quality_is_none_when_no_column_separates():
    df = make_history()
    df["km_since_service"] = 5000                 # no spread at all, so no signal
    assert analyze.cross_validated_quality(df) is None


def test_report_shows_the_cross_validated_figure_only_when_given(real):
    _, _, model, ranked = real
    with_figure = analyze.build_report(ranked, model, [], 0.83)
    assert "cross-validation" in with_figure and "83.0%" in with_figure
    assert "cross-validation" not in analyze.build_report(ranked, model, [])


def test_main_prints_the_cross_validated_figure(capsys):
    assert analyze.main([str(REAL_CSV)]) == 0
    assert "cross-validation" in capsys.readouterr().out