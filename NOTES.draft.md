<!--
DRAFT - NOT YOUR NOTES YET.
Everything below is a factual log of what was done and measured in this repo, prepared by the AI agent.
TASK.md step 10 asks for YOUR words. Do this:
  1. Read every line and check it against the repo (the commands are given, run them yourself).
  2. Delete what you cannot confirm or did not notice yourself. Rewrite the rest in your own voice.
  3. Fill in every [YOUR WORDS] marker honestly, or delete the sentence.
  4. Save the result as NOTES.md (replace the template) and delete this draft file.
verify.py only checks that the template prompts are gone and that the file has at least 250 characters.
It cannot tell whose words they are. That part is on you.
-->

# What I checked, and what the agent got wrong

## What the agent got wrong

Faults in the ORIGINAL code (found by reading and by running the failing tests):

- `wear_percent` used `//` (floor division). A car at 14,900 of 15,000 km therefore had wear 0 and was never flagged. It now uses true division (99.33).
- `needs_service` read a missing `last_service_km` as 0, which falsely flagged a car with no reading. `fleet_report.car_wear` did the opposite and crashed with `KeyError` on the same car.
- `fleet_summary` averaged with `//` (the average lost its decimals), divided by `len(fleet)` (crashes on an empty fleet), and the report printed it with `%d`.
- `fleet_utils.MILES_PER_KM = 1.609` is km per mile, the inverse of the factor needed. Distances came out about 2.6 times too large, under a "do not touch" comment.

Mistakes the AI agent made while fixing it, and how each was found:

- It claimed README/TASK/verify.py were corrupted ("mojibake"). A byte check showed they are valid UTF-8 and only the console displayed them wrongly. The claim was withdrawn.
- A test expected 17,900 km = 11,122.7 miles. The right value is 11,122.5. The test was wrong, not the code.
- Python's `f"{109.25:.1f}"` prints `109.2` (round-half-even). A report should say 109.3, so `format_number` now rounds half-up.
- The first logging test counted all handlers on the `km_wachter` logger. pytest's own logging plugin adds unnamed handlers, so the count was wrong. Tests now count only the named `km_wachter.*` handlers.
- Two existing tests in `test_config_loader.py` (`test_default_path_is_settings_cfg_in_the_current_directory`, `test_missing_default_file_raises_a_clear_config_error`) asserted that settings.cfg is looked up in the current directory. That requirement was changed on purpose (the job must work from any folder), so they were replaced, not weakened.

[YOUR WORDS: what did YOU catch while directing the agent, and how did you notice? If it is nothing, say what you checked instead.]

## What I checked before I accepted its work

Run these yourself from the repo folder:

- `python -m pytest -q` : 286 passed on the last run. Per module: test_km_wachter 65, test_fleet_report 29, test_fleet_utils 54, test_config_loader 46, test_log_util 20, test_analyze 72.
- `python verify.py` : 10 of 11 pass. The only FAIL is this NOTES.md check.
- Wear bug: a car at 14,900 km since service reports 99.3% and is flagged. Exactly 12,000 km (80.0%) is flagged, 11,999 km is not.
- 80% rule untouched: `SERVICE_INTERVAL_KM` is 15000 and `WARN_AT_PERCENT` is 80. They are now read from `settings.cfg` instead of being copied into the code. `git diff --quiet -- settings.cfg` exits 0, so that file is unchanged.
- Missing reading: a car with no `last_service_km` is not flagged and is listed in the report line "Skipped (missing or invalid readings)". Other bad data (text, negative, NaN, odometer below the last service) is treated the same way.
- Miles: 100 km = 62.1 miles. The factor is now exactly 1/1.609344.
- Style: `python -m pyflakes *.py` is clean. `python -m ruff check .` finds nothing outside `verify.py` (19 findings there, a protected file that was left alone).
- Run from another folder: pytest, `analyze.py` and the report give the same results, and the log file is written next to settings.cfg.

[YOUR WORDS: how do YOU know the fix is right and the rule is untouched? What did you run yourself?]

## What the data actually said

Measured on `fleet_history.csv` (120 cars, 26 broke down). Effect size is Cohen's d. A column counts as separating the groups if |d| is above about 0.43 for this many cars.

| Column | d | Result |
|---|---|---|
| km_since_service | +1.06 | strongest; 11,678 km (broke down) vs 7,261 km (ok) |
| avg_daily_km | +0.63 | used |
| load_factor | +0.53 | same signal as avg_daily_km (correlation 0.88), counted once |
| odometer_km | +0.01 | no difference |
| age_years | -0.00 | no difference |

So the "obvious" answer (old, high-mileage cars break down) is not what the data says. What matters is how far the car has run since its last service and how hard it is used each day.

How good is the score? `python analyze.py` prints two figures: 85.9% on the same cars the score was built from (optimistic) and 83.0% with 5-fold cross-validation on cars it had not seen. Both mean "the score ranks a car that broke down above one that did not, this often". The data set is small (26 breakdowns), so treat it as a ranking aid, not a prediction.

[YOUR WORDS: what surprised you in the data?]
