# Model 12 · Review and reproduce

## Offline review

Extract the ZIP. Open [report.html](../artifacts/model12/report.html) in a browser with JavaScript enabled. All interface data are embedded. The first view is the exploratory boosted account. Switch to **V12 · Primary** to see the original zero-trade result. The trade inspector shows the boosted account under the selected execution assumptions, including stops, exits and the time spent waiting. Its chart samples 20-second extremes for illustration. The simulation uses the underlying marks.

From the extracted project root, the standard-library verifier needs Python 3.11 or newer. The optional local viewer serves only report pages. Open [the local dashboard](http://127.0.0.1:3000/model12/) after starting the viewer.

```sh
python3 -S -m quant.m12_verify artifacts/model12
python3 -S tools/m3_preview.py --current 12
```

The verifier checks the supplied hashes, training records, score arithmetic, action choices, elapsed clocks, payment and marked-risk arithmetic, chronological routing, annual accounts, monthly resampling and decision criteria. It checks 445,352 decision rows under two forecast streams and 26,731 dispatched orders across 26 one-contract accounts. The hash manifest establishes internal consistency. It cannot authenticate the underlying data, detect missing signals, verify intramark prices or refit models. The three-contract, magnitude and sensitivity studies have separate tests. The Git bundle contains the tracked source history. To restore it use `git clone -b main futures-model12.bundle model12-source`. Generated reports and ledgers ship with the ZIP.

## Evidence files in artifacts/model12

| Files | Contents |
|---|---|
| summary.json, fits.json, seed.json | Main calendar, accounts, feature sets, training cutoffs and initial support for waiting |
| offers.csv.gz, ledger.csv.gz | Both stages with protected paths for both directions and execution settings, plus orders sent by each simulated policy |
| boost.csv.gz, boost-extra.csv.gz, boost-ledger.csv.gz | Supplemental forecasts, one-second predictions and dispatched orders |
| boost-fits.json, boost.json | Supplemental annual fit windows, gates, calibration and accounts |
| challenge.json, boost-challenge.json | Opportunity comparisons, timing attribution, shuffles and reference controls |
| trades.json, boost-trades.json, stress.json | Accounting by exit and setup, and decomposition of execution changes |
| magnitude.json | Forecasts of large payoff differences by period and probability bucket |
| seconds.json, boost-seconds.json | One-second replay and MES price comparison |
| scale.json, scale-control.json, scale-research.json | Three MES held together, stepped sales and raised stops on primary, forced and boosted entries |
| report.html, sha256.json | Standalone review and release hashes |

With the Python research dependencies, these additional diagnostics can be recomputed from the exported CSV files alone. The first two emit the contents of the two challenge JSON files.

```sh
python -m tools.m12_challenge
python -m tools.m12_challenge --boost
python -m tools.m12_swing_check
```

## Rebuild with private historical inputs

The ZIP excludes private market archives. Rebuilding requires the matching `data/m2` snapshots, `data/m3bars` minute-level ES observations and `data/m3_second` paired second data from the research workspace. Use the `research` and `archive` optional dependencies in pyproject.toml. The ES, NQ, RTY and VIX snapshot matrix uses seconds since 18:00 Eastern. ES in this archive is typically sampled at three-second intervals. [The 2019 archive](m3-minute.md) supplies only minute data for that earlier period. It cannot reproduce V12's below-minute clock.

These commands regenerate the research files. Use a separate working copy to preserve the original evidence.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m12_build --workers 3
python -m tools.m12_fit
python -m tools.m12_study
python -m tools.m12_wait_audit
python -m tools.m12_extension
python -m tools.m12_magnitude
python -m tools.m12_stress
python -m tools.m12_path_check
python -m tools.m12_report
python -S -m quant.m12_verify artifacts/model12
python -m unittest discover -s tests -q
```

The main output in `artifacts/m12_private` contains the intermediate feature panels and counterfactual paths. The public release includes only selected derived observations. In 2021–26 we retained the entire 1,482-date calendar. We excluded 116 roll dates from signaling, 26 other dates lacked files and five eligible tapes yielded no usable return. Signals were available on 1,335 dates. Of 223,677 first returns, 14,050 passed local tape checks without an independent minute file. Missing inputs are flagged. The sample does not support continuous one-second coverage over six years.
