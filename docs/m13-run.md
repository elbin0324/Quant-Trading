# Model 13 · Review and reproduce

## Open the dashboard

Extract the Model 13 ZIP and open [report.html](../artifacts/model13/report.html) in a browser with JavaScript enabled. The file is self-contained and works offline. Choose **Positive forecast only** to remove the participation target. Select a bar under **Trades per day** to inspect individual sessions. An evening trade belongs to the following futures date. The trade table shows the original V13 expected net at base costs for the side taken, including when viewing a different policy or stress test.

## Verify the accounts

From the extracted directory, use Python 3.11 or newer. No credentials, market data or third-party packages are needed for the first check. The optional second command serves the [local dashboard](http://127.0.0.1:3000/model13/) until you stop it with Ctrl+C.

```sh
python3 -S -m quant.m13_verify artifacts/model13
python3 -S tools/m3_preview.py --current 13
```

The [independent verifier](m13-verify.md) checks the published hashes, reconstructs forecast and cutoff arithmetic and replays the 12 continuous accounts across 1,482 sessions. It cannot infer missing market events or refit from the exported sample. Restore the tracked source history separately with `git clone -b main futures-model13.bundle model13-source`. Each ZIP contains the evidence for its own release. The Git bundle excludes generated reports and private data.

## What the ZIP contains

| Files under artifacts/model13 | Purpose |
|---|---|
| summary.json, fits.json | Calendar, accounts, selection settings, features and annual fits |
| calibration.csv.gz, offers.csv.gz | Previous-quarter observations and 40,618 evaluation proposals with paired payoffs and forecasts |
| ledger.csv.gz, daily.csv.gz | Dispatched orders, blocked proposals, account balances and coverage |
| challenge.json, components.json | Side comparisons, time selection, reaction types and forecast error |
| exits.json, seconds.json | Matched exit variants and the partial one-second sensitivity check |
| prior-fits.json, prior.csv.gz, prior-ledger.csv.gz, prior-study.json | Separate direction model, submissions and accounts |
| report.html, sha256.json | Offline view and file integrity checks |

The CSV exports include selected derived observations, including entry and exit prices. They exclude the underlying market archives. Join proposals and orders by `date`, `s`, `d`, `stage` and `trigger` after selecting one policy and scenario. `s` is the original touch and `trigger` is the action time, both in seconds from 18:00 Eastern. Exclude canceled and unresolved orders when counting completed trades.

## Recompute diagnostics

To install research dependencies, run `python -m pip install -e '.[research,archive]'` in a clean virtual environment at the project root. For an exact comparison keep the release intact and work in a separate copy. Some commands regenerate files.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m13_challenge
python -m tools.m13_exits
python -m tools.m13_components
python -m tools.m13_prior_study
python -m tools.m13_report
python -S -m quant.m13_verify artifacts/model13
```

## Rebuild from the original feeds

Full training and signal reconstruction require the matching private inputs in `data/m2` for sampled ES, NQ, RTY and VIX, `data/m3bars` for minute ES OHLCV, and `data/m3_second` for the partial paired second data. The [2019 minute history](m3-minute.md) cannot resolve the required event paths. [Feed context](m12-context.md) documents missing observations. The training archive begins in 2020. The first evaluation year is 2021.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m13_build --workers 3
python -m tools.m13_study
python -m tools.m13_grid --workers 3
python -m tools.m13_prior
python -m tools.m13_prior_study
python -m tools.m13_path_check
python -m tools.m13_report
python -S -m quant.m13_verify artifacts/model13
python -m unittest discover -s tests -q
```

The build keeps intermediate panels under `artifacts/m13_private`. The path check compares all 111 simulated execution fields against an independent sequential replay. Rebuilding the primary study reproduced all eight main study outputs byte for byte in this workspace. [Results and limitations](m13-results.md) explain why agreement between replays does not establish tradability.
