# Run and verify Model 7

## Inspect the offline package

The release includes a [trading dashboard](../artifacts/model7/report.html) and a separate [illustrated X review](../artifacts/model7/x-review.html). Both work offline. The links to original posts require internet access. From the extracted project directory, these commands need only Python 3.11 or later.

```sh
python3 -S -m quant.m7_verify artifacts/model7
python3 -S -m quant.m7_exit_verify artifacts/model7
python3 -S -m quant.m7_score artifacts/model7
python3 -S tools/m3_preview.py --current 7
```

The last command starts an optional viewer for [Model 7](http://127.0.0.1:3000/model7/) and [the X review](http://127.0.0.1:3000/model7/x/). Ctrl+C stops it. The Git bundle contains the source history. Generated outputs are in the ZIP.

The main verifier checks release file digests, development selection, public source hashes, annual fit dates, thresholds, 36 primary accounts, nine controls and the nine decision criteria. It rebuilds thresholds from earlier-quarter scores and the maximum score on each previous date in the same trading window. The exit verifier checks 42 exploratory accounts against published scores. It accepts the exploratory thresholds as given. The scoring command reconstructs six selected decisions from their input vectors. None of these commands refits a model, authenticates the data vendor or verifies that all possible signals arrived. The separate private path audit replays the earlier contact records, trigger context and exits on the source tape.

## Files in artifacts/model7

| File | Contents |
| --- | --- |
| summary.json | Participation, scheduled days, decisions, controls, bootstrap intervals and stress tests |
| selection.json and fits/ | Decision hashes and six annual models |
| offers.csv.gz and calibration.csv.gz | 96,865 evaluation triggers and earlier quarterly forecasts |
| ledger.csv.gz and controls.csv.gz | Submitted orders for every period, model and scenario |
| explanations.json | Six cases for the [offline scorer](m7-explain.md) |
| alternatives.json, exit-offers.csv.gz and exit-ledger.csv.gz | [Exit variants](m7-followup.md), scores and account decisions |
| diagnosis.json and calibration.json | Prior model diagnosis and current forecast errors |
| micro.json, seconds.json and paths.json | Market studies and private audit counts |
| calls.json and x-review.html | Separate [case study](m7-call-check.md) and public post references |
| report.html and sha256.json | Standalone dashboard and release digests |

Read gzipped CSVs with gzip. The primary forecasts are signed long gross dollars. The exploratory forecasts encode the preferred direction times its nonnegative predicted gross. A zero means neither direction has a positive forecast. Subtract $3.72 from the absolute forecast before comparing with the lagged window threshold. Higher cost scenarios keep the same forecast screen. Each session clock starts at 18:00 Eastern the previous evening. `s` is contact, `trigger` is the decision, `entry_s` and `exit_s` are simulated fills. Balances restart at $30,000 in 2021, 2024 and 2025. Each scenario is a separate simulation.

## Reproduce privately

Use the matching private market files, research and archive dependencies from [the prior run](m6-run.md#rebuild-privately). Build the M6 primary and seconds panels and run through `tools.m6_offers`. The 6C diagnosis requires the earlier [6C artifacts](m6c-run.md). Use a clean research directory. Preserve the original lock. Vendor revisions, parquet compression, numerical libraries or a different platform may change digests. The release supplies aggregate evidence and fitted parameters. It excludes private caches and raw market data.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m7_context --fetch
python -m tools.m7_context --verify
python -m tools.m7_panel --years 2020 2021 2022 2023
python -m tools.m7_train --years 2021 2022 2023
python -m tools.m7_study development
python -m tools.m7_panel --years 2024 2025 2026
python -m tools.m7_train --years 2024 2025 2026
python -m tools.m7_study validation
python -m tools.m7_study final
python -m tools.m7_study collect
python -m tools.m7_alternatives build
python -m tools.m7_alternatives compare
python -m tools.m7_explain artifacts/model7/explanations.json
python -m tools.m7_seconds build
python -m tools.m7_seconds replay > artifacts/model7/seconds.json
python -m tools.m7_paths --years 2020 2021 2022 2023 2024 2025 2026 seconds > artifacts/model7/paths.json
python -m tools.m7_micro > artifacts/model7/micro.json
python -m tools.m7_diagnosis --tape data/m2 > artifacts/model7/diagnosis.json
python -m tools.m7_calibration > artifacts/model7/calibration.json
python -m tools.m7_report
python -m unittest discover -s tests -q
```

The X check is independent of the trading model. With the original private snapshots, run the following before the last report build. Pandoc renders the accompanying Markdown. Store the three Yahoo chart responses as `SP_5d.json`, `ESH27` and `NQH27` for SPY, ESH27.CME and NQH27.CME at one-minute resolution. Store each original X oEmbed response under `p` followed by its status ID. Later five-day responses have different dates.

```sh
python -m tools.m7_call_check PRICE_FOLDER POST_FOLDER > artifacts/model7/calls.json
python -m tools.m7_notes PRICE_FOLDER POST_FOLDER
python -m tools.m7_report
```
