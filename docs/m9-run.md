# Run and verify Model 9

## Explore without a broker

Open [the report](../artifacts/model9/report.html) in the extracted research ZIP with JavaScript enabled. The default view carries the same $30,000 simulation through 2022–26. Choose a period to inspect historical controls, position sizes and other entry models. Under **Inside a position**, choose **Best**, **Worst** or filter for a partial sale or tightened stop. On the three-contract refit and prior screens a path illustration compares simulated exits at the same entry. Green shows favorable movement in multiples of initial stop distance. Gold illustrates a separate one-risk-unit trail without targets. The chart uses sampled extrema. The account calculations use the original observations. Interrupted paths without a comparable trace have no illustration.

To serve the HTML locally or check the included evidence, run the following individually from the extracted ZIP root with Python 3.11 or later. The viewer listens on localhost at [the review page](http://127.0.0.1:3000/model9/) until interrupted.

```sh
python3 -S -m quant.m9_verify artifacts/model9
python3 -S -m quant.m9_dynamic_verify artifacts/model9
python3 -S -m quant.m9_ladder_verify artifacts/model9
python3 -S tools/m3_preview.py --current 9
```

The first verifier checks hashes, the frozen development evidence, decision arithmetic and the original 90 accounts. The second replays 36 two-contract accounts. The third checks 260,100 price paths and 162 three-contract accounts. The latter two also check earlier-only training counts and can compare the incoming Model 8 forecasts when the matching prior release is present. All three run without private prices. A supplied manifest establishes internal consistency and cannot authenticate the original market data. These checks cannot discover missing signals, verify intramark moves or refit models from raw market feeds. Refer to the separate [review](m9-integrated-audit.md) for the additional private calculations.

The Git bundle contains tracked code, tests and documentation. To restore it run `git clone -b main futures-model9.bundle model9-source`. Generated evidence is in the ZIP. No credentials or market data tapes are included.

## Evidence in artifacts/model9

| Files | Contents |
|---|---|
| report.html, trace.json | Standalone explorer and sampled same-entry illustrations |
| continuous.json | Three-contract refit, ordinary and stress, one continuous account per rule |
| ladder.json, ladder.csv.gz, ladder-actions.csv.gz | Three-contract accounts, every candidate outcome and management forecasts. Selection is a bitmask with 1 for all signals, 2 for the two-contract screen and 4 for the three-contract screen. Counterfactual clocks can postdate a chosen exit. |
| quantity.json, protect.json | Size comparisons and protection without fixed profit targets |
| integrated.json, integrated.csv.gz, early.csv.gz, stability.json | Two-contract adverse decisions, entry refits, controls and stability results |
| dynamic.json, dynamic.csv.gz, actions.csv.gz | Two-contract decisions and realized cash under six policies, plus decision forecasts |
| defense.json, partial-open.json, open.json | Early reductions, unrestricted two-contract policies and five-family entry comparisons |
| summary.json, freeze.json, fits/, calibration.csv.gz, ledger.csv.gz, offers.csv.gz | Original one-contract Model 9 work, annual fits, decisions, accounts and controls |
| b-* | Direct forecast comparisons |
| seconds.json, participation.json, lab.json, attribution.json, partial.json, bridge.json | Partial one-second coverage and prior diagnostics with superseded trading limits |

## Reproduce the research with the private workspace

Use the research and archive dependencies in pyproject.toml and the matching [Model 8 inputs](m8-run.md), annual and seconds panels, earlier price and context archives and original forecasts. Start with a separate working copy to preserve the supplied evidence. The following assumes a Python environment containing the research dependencies. Keep the original development lock in place. A difference in the data, dependency versions, floating-point calculations or parquet encoding can cause a lock mismatch. Do not replace that lock to force a match.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m9_events --years 2020 2021 2022 2023 2024 2025 2026 seconds --workers 2
python -m tools.m9_paths --years 2020 2021 2022 2023 2024 2025 2026 seconds --workers 2
python -m tools.m9_train --years 2021 2022 2023
python -m tools.m9_study development
python -m tools.m9_train --years 2024 2025 2026
python -m tools.m9_study validation
python -m tools.m9_study final
python -m tools.m9_study collect
python -m tools.m9_bridge
python -m tools.m9_attribution
python -m tools.m9_direct
python -m tools.m9_participation
python -m tools.m9_lab
python -m tools.m9_seconds
python -m tools.m9_sparsity --sensitivities
python -m tools.m9_partial
python -m tools.m9_partial --open
python -m tools.m9_open
python -m tools.m9_dynamic
python -m tools.m9_defense
python -m tools.m9_integrated
python -m tools.m9_stability
python -m tools.m9_quantity
python -m tools.m9_ladder
python -m tools.m9_protect
python -m tools.m9_continuous
python -m tools.m9_trace
python -m tools.m9_report
python -m unittest discover -s tests -q
```

The last report command rebuilds the HTML and local manifest. The results are for historical research. No command in this sequence submits orders.
