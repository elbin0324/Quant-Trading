# Inspect and reproduce the daily trading study

## Inspect the release

Extract the Model 6C archive and open the [frequency dashboard](../artifacts/model6c/report.html). Select a period, execution scenario and bar for the daily trade count. The calendar includes the dates with no trade. All accounts are simulated. The program does not communicate with a broker.

From the extracted project root, these commands need only Python 3.11 or later.

```sh
python3 -m quant.m6c_verify artifacts/model6c
python3 -m quant.m6c_score artifacts/model6c/example-2025.json
python3 -m quant.m6c_score artifacts/model6c/example-2026.json
python3 tools/m3_preview.py --current 6c
```

The last command provides an optional [local viewer](http://127.0.0.1:3000/model6c/). Press Ctrl+C to stop it. The private ZIP includes the current generated outputs. The Git bundle contains the project history without generated data.

The two examples are the first ordinary submissions of 2025 and 2026. Each contains a prepared feature vector and earlier peaks for that trigger window. The [scorer](../quant/m6c_score.py) replays the shared regression and compares the forecast to the historical cutoff and $3.72 expense. A passing score is only an opportunity. Simultaneous signals, account availability and risk checks still govern submission.

The independent [verifier](../quant/m6c_verify.py) checks file hashes, recalculates daily thresholds from published calibration and trigger scores, reconstructs the first feasible order for each window and checks all twelve ledgers. It verifies trade counts, net and gross amounts, drawdown, monthly intervals and frequency by year. It cannot authenticate the source markets or prove there were no missing signals. Repeating the training, clock controls and seconds exercise requires the private data.

## Inspect individual records

| File in artifacts/model6c | Contents |
| --- | --- |
| summary.json | Calendar and status of all dates, frequency, economics and the cost filter |
| comparison.json | All 32 controls, paired daily differences and economic checks |
| fits/ | Six annual JSON models with scaling, interactions, plan-specific coefficients and dates |
| calibration.csv.gz | Earlier-quarter trigger scores using each year's model |
| offers.csv.gz | One row for each of 294,943 observable entry triggers with score and cutoff |
| ledger.csv.gz | One row per submitted order in each scenario, including prices and exit reasons |
| seconds.json | Separate partial one-second experiment and matched MES marks |

Read compressed CSV files with gzip. The session clock starts at 18:00 Eastern on the preceding calendar day. The contact occurred at `s`, the entry instruction at `trigger_s`, and the simulated fills at `entry_s` and `exit_s`. The score and threshold use units of planned risk. Multiply by `pts` and five for USD. Negative results use a minus sign. The account starts fresh in 2021, 2024 and 2025. The single-year chart rebases each year to $30,000 for viewing.

## Private reproduction

Prepare the [Model 6 inputs](m6-run.md#rebuild-privately) including the original frozen study, seconds panel, trigger offers and 6B scored tables in a separate checkout with the research and archive dependencies. The earlier model results remain unchanged. These commands run from the directory containing pyproject.toml.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m6c_fit
python -m tools.m6c_run replay
python -m tools.m6c_run comparison
python -m tools.m6c_seconds
python -m tools.m6c_release
python -m quant.m6c_verify artifacts/model6c
python -m unittest discover -s tests -q
```

The fit compares every evaluation and calibration score against a second call to the shared solver with future labels masked. The [engine tests](../tests/test_m6c_engine.py) cover threshold timing, changes to later observations, same-second ties, session risk, different delays and stale contacts. The [plan](m6c-plan.md) explains why participation and profitability have separate criteria. Keep private archives out of the release.
