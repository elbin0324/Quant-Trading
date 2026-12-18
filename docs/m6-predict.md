# Replay a Model 6 forecast offline

From the extracted project root, run either example with Python 3.11 or later. The [scorer](../quant/m6_predict.py) uses only the standard library. The two contacts and all twelve half-year fits are JSON files in `artifacts/model6/portable/`. No connection, trading account or market data service is needed.

```sh
python -m quant.m6_predict artifacts/model6/portable/final-example.json
python -m quant.m6_predict artifacts/model6/portable/development-example.json
```

These are the contacts with the highest estimated net value in their respective reports, including contacts where the engine stayed flat. Each example checks all six forecasts against the saved report values after scoring.

| Example | Contact, Eastern | Fit used | Highest estimate on one MES | Decision |
| --- | --- | --- | ---: | --- |
| Final | July 29, 2026 at 14:40:26 | July 1, 2026 | Reject −$0.23936 | Cash |
| Development | February 24, 2023 at 15:55:17 | January 1, 2023 | Retest +$0.11704 | Watch for a retest |

The [plan scores](m6-learn.md) estimate net dollars at first contact. The engine selects cash unless the best estimate is strictly positive. A positive signal can expire without entry, as the development retest did. The command scores one contact before account limits. It cannot identify contacts from new prices, simulate subsequent fills, access a broker or send orders.

## Input and output

* `date` is the ISO futures session date. It selects the January or July fit automatically. The scorer rejects the uncalibrated 2020 warm-up, sessions without archived contacts and dates beyond December 11, 2026.
* `s` is the integer number of seconds since 18:00 Eastern on the preceding day. The allowed session range is 0 through 82,799.
* `features` contains the 200 named, finite `x_` values frozen at contact. Their names must match the chosen fit exactly. The file contains no sequence of subsequent prices or fills. Preparing another valid vector requires the original contact and feature calculations. The scorer cannot establish whether user-supplied measurements were observable at that time.
* `expected_scores` is an optional mapping from plan name to reference net dollars. The command checks it with an absolute tolerance of $10⁻¹⁰. For a separate input location, pass `--models artifacts/model6/portable`.

The output includes the fit cutoff, last training session, scores, highest-ranked plan and decision. A successful reference check adds `reference_checked`. Ties between positive forecasts use the plan order in the fit.

## Reproduction checks

Each fit contains the training transformations, prior means, ridge coefficients, tree splits and leaf values, and calibration weights. The scorer uses double precision for the linear calculation. It converts the scaled tree inputs to single precision before comparing them with the original double-precision thresholds, matching the fitted estimator.

The [exporter](../tools/m6_export.py) used the same scoring function to replay **99,024 contacts** from 2021 through December 11, 2026. All highest-ranked plans and cash decisions matched. Across all six plans, the largest absolute difference was $1.25 × 10⁻¹⁴ or less for ridge and $1.78 × 10⁻¹⁵ or less for calibrated scores. Historical means and tree forecasts matched exactly. This verifies numerical replay of stored inputs. It cannot validate the underlying data or establish trading performance.

Run `python -m unittest tests.test_m6_predict` for the synthetic checks. Rebuilding the export with `python -m tools.m6_export` also requires the research and archive dependencies, private event and prediction tables, reports and trusted local estimators generated during the study. The exporter checks those estimators against their recorded digests before loading them. Use only trusted private fits for rebuilding. The public scorer never loads serialized Python objects.
