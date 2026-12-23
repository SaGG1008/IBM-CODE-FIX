# SUMMARY 1/2: Breakdown risk is driven by km_since_service (d=1.06: 11,678 km vs 7,261 km) and avg_daily_km (d=0.63); load_factor (d=0.53) is the same signal (r=0.88), so it counts once.
# SUMMARY 2/2: Total mileage (odometer_km, d=0.01) and age_years (d=-0.00) do NOT separate broken-down cars from the rest, so the score ignores them.
#
# analyze.py
# Make KM-Waechter smarter. The 80% rule only warns you once a car is nearly worn. Here you find
# which cars are most likely to break down SOON, from their history, and rank them by risk, so the
# fleet team fixes the risky ones first.
#
# fleet_history.csv (the file named by history_file in settings.cfg) has one row per car and a
# "broke_down" column (1 = it later broke down).
#
# How it works (no machine learning, only pandas):
#   1. load_history()   reads and cleans the CSV (bad rows are dropped and reported, not hidden).
#   2. compare_groups() compares the cars that broke down with those that did not, column by
#                       column, using the effect size (Cohen's d). A column "separates" only if
#                       its effect is larger than chance alone would give for this many cars.
#   3. build_model()    keeps the separating columns. Two columns that say almost the same thing
#                       (|correlation| >= MAX_FEATURE_CORRELATION) count once, the stronger one.
#   4. score_cars()     risk 0-100 per car: 50 is an average car on the chosen columns, 100 and 0
#                       are Z_CLIP standard deviations worse / better. A missing value counts as
#                       average (neutral) and is reported in "inputs_missing".
#   5. cross_validated_quality()  re-checks the score on cars the model was not built from, because
#                       a score always looks good on the cars it learned from.
#   6. main()           prints the comparison and the cars ranked by risk, highest first, and which
#                       risky cars the 80% rule has not flagged yet.
#
# Run it with:  python analyze.py [path/to/history.csv]

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

import fleet_utils
from config_loader import (
    SETTINGS_FILE,
    ConfigError,
    get_setting,
    load_settings,
    resolve_path,
)
from km_wachter import SERVICE_INTERVAL_KM, WARN_AT_PERCENT, wear_percent

ID_COLUMN = "car_id"
TARGET = "broke_down"
KM_SINCE_SERVICE_COLUMN = "km_since_service"   # lets us compare each car with the 80% rule

SIGNIFICANCE_Z = 1.96            # a column separates if |d| exceeds this many standard errors (~95%)
MAX_EFFECT = 5.0                 # |d| is capped so a column with no spread cannot give infinity
MAX_FEATURE_CORRELATION = 0.8    # above this, two columns are treated as the same signal
Z_CLIP = 3.0                     # a car more than 3 standard deviations out is scored as 3
MIN_CARS_PER_GROUP = 2           # need at least this many broken-down and working cars
TOP_UNFLAGGED_SHOWN = 10         # how many not-yet-flagged risky cars to list at the end
CV_FOLDS = 5                     # groups used to test the model on cars it was not built from


class AnalysisError(ValueError):
    """The history data cannot be analysed (missing file, no usable rows, no signal ...)."""


@dataclass(frozen=True)
class RiskModel:
    """What the analysis learned: which columns matter, and how to turn a car into a score."""

    comparison: pd.DataFrame          # one row per column: means, effect size, separates yes/no
    weights: dict[str, float]         # signed effect size of every column used in the score
    means: dict[str, float]           # fleet average of each used column (the "neutral" value)
    stds: dict[str, float]            # fleet spread of each used column
    redundant: dict[str, str]         # separating columns left out -> the column they duplicate


def default_history_path() -> Path:
    """Return the history file named in settings.cfg, resolved next to settings.cfg."""
    name = get_setting(load_settings(), "history_file", "fleet_history.csv")
    return resolve_path(name, SETTINGS_FILE)


def feature_columns(df: pd.DataFrame) -> list[str]:
    """Return the columns that describe a car (everything except the id and the outcome)."""
    return [c for c in df.columns if c not in (ID_COLUMN, TARGET)]


def clean_history(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Return (clean data, notes). Bad rows and unusable columns are dropped and reported."""
    notes: list[str] = []
    if TARGET not in raw.columns:
        raise AnalysisError(f"the history has no {TARGET!r} column (columns: {list(raw.columns)})")
    df = raw.copy()

    outcome = pd.to_numeric(df[TARGET], errors="coerce")
    bad_outcome = ~outcome.isin([0, 1])
    if bad_outcome.any():
        notes.append(f"{int(bad_outcome.sum())} row(s) dropped: {TARGET} is not 0 or 1")
    df = df[~bad_outcome].copy()
    df[TARGET] = outcome[~bad_outcome].astype(int)

    if ID_COLUMN in df.columns:
        repeated = df[ID_COLUMN].duplicated()
        if repeated.any():
            notes.append(f"{int(repeated.sum())} row(s) dropped: repeated {ID_COLUMN} (first one kept)")
        df = df[~repeated].copy()

    for column in feature_columns(df):
        numbers = pd.to_numeric(df[column], errors="coerce").replace([math.inf, -math.inf], math.nan)
        if numbers.notna().sum() == 0:
            notes.append(f"column {column!r} ignored: it has no numeric values")
            df = df.drop(columns=column)
            continue
        invalid = numbers.isna() & df[column].notna()
        if invalid.any():
            notes.append(f"{int(invalid.sum())} non-numeric value(s) in {column!r} treated as missing")
        df[column] = numbers
    return df.reset_index(drop=True), notes


def load_history(path: str | Path | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Read and clean the history CSV; return (data, notes). Raises AnalysisError if unusable."""
    path = Path(path) if path is not None else default_history_path()
    try:
        raw = pd.read_csv(path)
    except FileNotFoundError:
        raise AnalysisError(f"history file not found: {path}") from None
    except pd.errors.EmptyDataError:
        raise AnalysisError(f"history file is empty: {path}") from None
    except (pd.errors.ParserError, UnicodeDecodeError) as e:
        raise AnalysisError(f"history file cannot be read as CSV ({path}): {e}") from None
    except OSError as e:
        raise AnalysisError(f"cannot read history file {path}: {e}") from None
    return clean_history(raw)


def _effect_size(broke: pd.Series, ok: pd.Series) -> float:
    """Cohen's d: difference of the group means in units of the pooled standard deviation."""
    n1, n0 = len(broke), len(ok)
    if n1 < 2 or n0 < 2:
        return math.nan
    pooled_variance = ((n1 - 1) * broke.var() + (n0 - 1) * ok.var()) / (n1 + n0 - 2)
    difference = broke.mean() - ok.mean()
    if pooled_variance == 0:
        return 0.0 if difference == 0 else math.copysign(MAX_EFFECT, difference)
    return max(-MAX_EFFECT, min(MAX_EFFECT, difference / math.sqrt(pooled_variance)))


def compare_groups(df: pd.DataFrame) -> pd.DataFrame:
    """Compare broken-down and working cars on every column; say which columns separate them."""
    rows = []
    for column in feature_columns(df):
        broke = df.loc[df[TARGET] == 1, column].dropna()
        ok = df.loc[df[TARGET] == 0, column].dropna()
        effect = _effect_size(broke, ok)
        has_both = len(broke) > 0 and len(ok) > 0
        needed = SIGNIFICANCE_Z * math.sqrt(1 / len(broke) + 1 / len(ok)) if has_both else math.nan
        rows.append({
            "column": column,
            "mean_broke_down": broke.mean() if len(broke) else math.nan,
            "mean_ok": ok.mean() if len(ok) else math.nan,
            "effect": effect,
            "needed": needed,
            "separates": bool(abs(effect) > needed) if not math.isnan(effect) else False,
        })
    columns = ["column", "mean_broke_down", "mean_ok", "effect", "needed", "separates"]
    return pd.DataFrame(rows, columns=columns)


def build_model(df: pd.DataFrame) -> RiskModel:
    """Choose the columns that predict a breakdown and learn how to score a car from them."""
    if df.empty:
        raise AnalysisError("no usable rows in the history")
    if TARGET not in df.columns:
        raise AnalysisError(f"the history has no {TARGET!r} column")
    broke_count = int((df[TARGET] == 1).sum())
    ok_count = int((df[TARGET] == 0).sum())
    if broke_count < MIN_CARS_PER_GROUP or ok_count < MIN_CARS_PER_GROUP:
        raise AnalysisError(
            f"need at least {MIN_CARS_PER_GROUP} cars that broke down and {MIN_CARS_PER_GROUP} that did not "
            f"(have {broke_count} and {ok_count}), otherwise there is nothing to compare"
        )
    comparison = compare_groups(df)
    candidates = comparison[comparison["separates"]].copy()
    candidates["strength"] = candidates["effect"].abs()
    candidates = candidates.sort_values("strength", ascending=False)

    correlations = df[feature_columns(df)].corr()
    chosen: list[str] = []
    redundant: dict[str, str] = {}
    for column in candidates["column"]:
        twin = next((c for c in chosen if abs(correlations.loc[column, c]) >= MAX_FEATURE_CORRELATION), None)
        if twin is None:
            chosen.append(column)
        else:
            redundant[column] = twin
    if not chosen:
        raise AnalysisError("no column separates the cars that broke down from the others")

    effects = comparison.set_index("column")["effect"]
    return RiskModel(
        comparison=comparison,
        weights={c: float(effects[c]) for c in chosen},
        means={c: float(df[c].mean()) for c in chosen},
        stds={c: float(df[c].std(ddof=0)) for c in chosen},
        redundant=redundant,
    )


def score_cars(df: pd.DataFrame, model: RiskModel) -> pd.DataFrame:
    """Return a copy of df with a risk_score (0-100) per car, plus the 80%-rule comparison.

    50 is an average car on the chosen columns; higher is riskier. A missing or non-numeric
    value counts as average, and inputs_missing says how many of a car's inputs were missing.
    """
    absent = [c for c in model.weights if c not in df.columns]
    if absent:
        raise AnalysisError(f"cannot score: column(s) missing from the data: {absent}")
    scored = df.copy()
    raw = pd.Series(0.0, index=scored.index)
    missing = pd.Series(0, index=scored.index)
    for column, weight in model.weights.items():
        values = pd.to_numeric(scored[column], errors="coerce").replace([math.inf, -math.inf], math.nan)
        spread = model.stds[column]
        z = (values - model.means[column]) / spread if spread > 0 else values * 0.0
        raw = raw + weight * z.clip(-Z_CLIP, Z_CLIP).fillna(0.0)
        missing = missing + values.isna().astype(int)
    total_weight = sum(abs(w) for w in model.weights.values())
    scored["risk_score"] = (50 + 50 * raw / (Z_CLIP * total_weight)).clip(0, 100)
    scored["inputs_missing"] = missing

    if KM_SINCE_SERVICE_COLUMN in scored.columns:
        km = pd.to_numeric(scored[KM_SINCE_SERVICE_COLUMN], errors="coerce")
        scored["wear_percent"] = km.map(
            lambda v: wear_percent(v, SERVICE_INTERVAL_KM) if pd.notna(v) else math.nan
        )
        scored["rule_flagged"] = scored["wear_percent"] >= WARN_AT_PERCENT
    return scored


def rank_cars(scored: pd.DataFrame) -> pd.DataFrame:
    """Return the cars ordered by risk, highest first (ties by car id), with a rank column."""
    if scored.empty:
        return scored.assign(rank=pd.Series(dtype=int))
    if ID_COLUMN in scored.columns:
        ranked = scored.sort_values(["risk_score", ID_COLUMN], ascending=[False, True], kind="stable")
    else:
        ranked = scored.sort_values("risk_score", ascending=False, kind="stable")
    ranked = ranked.reset_index(drop=True)
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    return ranked


def score_quality(scored: pd.DataFrame) -> float | None:
    """Return the AUC of risk_score against the real outcomes (0.5 = coin flip, 1.0 = perfect).

    Measured on the same cars the model learned from, so it is optimistic. None if the data
    does not hold both outcomes.
    """
    if TARGET not in scored.columns:
        return None
    broke = int((scored[TARGET] == 1).sum())
    ok = int((scored[TARGET] == 0).sum())
    if broke == 0 or ok == 0:
        return None
    ranks = scored["risk_score"].rank(method="average")
    return float((ranks[scored[TARGET] == 1].sum() - broke * (broke + 1) / 2) / (broke * ok))


def cross_validated_quality(df: pd.DataFrame, folds: int = CV_FOLDS) -> float | None:
    """Return the AUC of the risk score on cars the model was NOT built from.

    The cars are split into folds (broken-down and working cars spread evenly, in file order,
    so the result is the same on every run). For each fold the model is built from the other
    folds and used to score that fold. None if the data is too small or a fold has no signal.
    """
    broke = df[TARGET] == 1
    folds = min(folds, int(broke.sum()), int((~broke).sum()))
    if folds < 2:
        return None
    fold_of = pd.Series(0, index=df.index)
    for group in (broke, ~broke):
        fold_of[group] = [i % folds for i in range(int(group.sum()))]
    risk = pd.Series(math.nan, index=df.index)
    for fold in range(folds):
        held_out = fold_of == fold
        try:
            model = build_model(df[~held_out])
        except AnalysisError:
            return None
        risk[held_out] = score_cars(df[held_out], model)["risk_score"]
    return score_quality(df.assign(risk_score=risk))


def _comparison_text(model: RiskModel) -> str:
    table = model.comparison

    def verdict(row: pd.Series) -> str:
        if row["column"] in model.weights:
            return "USED"
        if row["column"] in model.redundant:
            return f"same signal as {model.redundant[row['column']]}"
        return "no difference"

    shown = pd.DataFrame({
        "column": table["column"],
        "mean (broke down)": table["mean_broke_down"].map(lambda v: f"{v:,.2f}"),
        "mean (ok)": table["mean_ok"].map(lambda v: f"{v:,.2f}"),
        "effect d": table["effect"].map(lambda v: "n/a" if pd.isna(v) else f"{v:+.2f}"),
        "needed |d|": table["needed"].map(lambda v: "n/a" if pd.isna(v) else f"{v:.2f}"),
        "verdict": table.apply(verdict, axis=1),
    })
    return shown.to_string(index=False)


def _ranking_text(ranked: pd.DataFrame) -> str:
    shown = pd.DataFrame({"rank": ranked["rank"]})
    if ID_COLUMN in ranked.columns:
        shown[ID_COLUMN] = ranked[ID_COLUMN]
    shown["risk"] = ranked["risk_score"].map(fleet_utils.format_number)
    if "wear_percent" in ranked.columns:
        shown["wear %"] = ranked["wear_percent"].map(
            lambda v: "n/a" if pd.isna(v) else fleet_utils.format_number(v)
        )
        shown["80% rule"] = ranked["rule_flagged"].map({True: "DUE", False: "-"})
    if TARGET in ranked.columns:
        shown["actually broke down"] = ranked[TARGET].map({1: "YES", 0: "-"})
    if ranked["inputs_missing"].any():
        shown["inputs missing"] = ranked["inputs_missing"]
    return shown.to_string(index=False)


def build_report(
    ranked: pd.DataFrame, model: RiskModel, notes: list[str], held_out_quality: float | None = None
) -> str:
    """Return the full text report: data notes, group comparison, ranking, early warnings.

    held_out_quality is the cross_validated_quality() result; it is shown when given.
    """
    lines = ["Breakdown-risk analysis", "=" * 60]
    lines += [f"NOTE: {n}" for n in notes]
    broke = int((ranked[TARGET] == 1).sum()) if TARGET in ranked.columns else 0
    lines.append(f"{len(ranked)} cars, {broke} of them broke down.")
    lines += ["", "Which columns separate the cars that broke down from the rest?", _comparison_text(model)]
    lines.append("")
    lines.append("Risk score = weighted distance from the fleet average on: "
                 + ", ".join(f"{c} ({w:+.2f})" for c, w in model.weights.items()))
    quality = score_quality(ranked)
    if quality is not None:
        lines.append("Check: the score ranks a car that broke down above one that did not "
                     f"{fleet_utils.format_number(quality * 100)}% of the time (in-sample, so optimistic).")
    if held_out_quality is not None:
        lines.append("Check on cars the model was not built from (cross-validation): "
                     f"{fleet_utils.format_number(held_out_quality * 100)}% (the more honest figure).")
    lines += ["", "Cars ranked by risk, highest first:", _ranking_text(ranked)]
    if "rule_flagged" in ranked.columns:
        early = ranked[~ranked["rule_flagged"]].head(TOP_UNFLAGGED_SHOWN)
        lines += ["", f"Highest-risk cars the {WARN_AT_PERCENT}% rule has NOT flagged yet (fix these early):"]
        lines.append(_ranking_text(early) if len(early) else "  none")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Run the analysis and print the report. Returns 0 on success, 1 if the data is unusable."""
    args = sys.argv[1:] if argv is None else argv
    try:
        df, notes = load_history(args[0] if args else None)
        model = build_model(df)
        ranked = rank_cars(score_cars(df, model))
    except (AnalysisError, ConfigError) as e:
        print(f"analysis failed: {e}", file=sys.stderr)
        return 1
    print(build_report(ranked, model, notes, cross_validated_quality(df)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
