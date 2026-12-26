# Run and verify Model 8

## Review the release

Open [report.html](../artifacts/model8/report.html) in a browser with JavaScript enabled. The dashboard works offline. Select the period and execution assumptions, then click a point on the equity curve or filter by setup, disagreement with the setup, time and outcome. The explorer includes 4,970 completed trades under ordinary and combined-stress assumptions. It shows a position's gross path in 16 equal time intervals, rounded to whole percentages of the initial stop distance. The original account controls all displayed trades.

From the extracted ZIP root, run these optional commands with Python 3.11 or later.

```sh
python3 -S -m quant.m8_verify artifacts/model8
python3 -S tools/m3_preview.py --current 8
```

The second starts a [local viewer](http://127.0.0.1:3000/model8/). Stop it with Ctrl+C. Older dashboards belong to their respective releases. The Git bundle contains source and documentation. To extract the history, run `git clone -b main futures-model8.bundle model8-source` in the directory containing the bundle.

The verifier checks digests, frozen source, the three development fits against their locked hashes, annual schema and timing, forecast arithmetic and earlier-only rolling thresholds on 95,535 evaluation triggers. It replays 72 model accounts and nine controls and checks the primary decision criteria. It cannot authenticate the original feeds, discover missing triggers, refit private data, validate the underlying price paths or independently reproduce every optional experiment from the ZIP. Hashes show file consistency. Keep an original copy before rebuilding reports or regenerating a manifest.

## Where to look in artifacts/model8

| Files | Purpose |
| --- | --- |
| summary.json, freeze.json, fits/ | Main [study](m8-results.md), calendar, decision record and six annual fits |
| offers.csv.gz, calibration.csv.gz | Forecasts and initial fourth-quarter threshold history |
| ledger.csv.gz | All primary, control and option account orders |
| current-losses.json, direction.json, clock.json | [Losses](m8-results.md), [forecast contributions](m8-direction.md) and [time of day](m8-clock.md) |
| current-risk.json, targets.json, veto.json | Full account [risk](m8-risk.md), [profit target](m8-targets.md) and [filter](m8-veto-plan.md) comparisons |
| losses.json, risk.json | Earlier [Model 7 diagnosis](m8-losses.md) and risk comparison |
| gex-spy.json, gex-spx.json, snapshots.json | [Intraday GEX source checks](m8-gex-research.md) with recovered files and [matched study](m8-snapshots.md) on the original sample |
| refit.json, seconds.json | Independent numerical checks and [one-second replay](m8-seconds.md) |
| inspect.json, report.html, sha256.json | Trade context and post-fill summaries, dashboard and integrity manifest |

The futures session clock starts at 18:00 Eastern the previous evening. `s` denotes the contact, `trigger` the decision and `entry_s` and `exit_s` the delayed marks. The account resets to $30,000 at the start of 2021, 2024 and 2025. The signed gross forecast represents a long. Use its absolute value less $3.72 to compare with the applicable earlier-only threshold. The model's q estimates the share of absolute movement favorable to a long. It is weighted by payoff magnitude and is unsuitable as a win probability.

## Rebuild privately

Use the matching licensed market data and local environment with the research and archive dependencies in [pyproject.toml](../pyproject.toml). The package excludes raw feeds and intermediate market caches. Start with the private [ES, peer, volume, options and calendar inputs](m6-run.md#rebuild-privately), the Model 6 option caches, [lagged Cboe data](m7-run.md#reproduce-privately), and the separate one-second series. Use a clean research copy. Different libraries, data revisions, compression or ordering can change the frozen development hashes. If a hash differs, inspect the change before comparing results.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m8_panel --years 2020 2021 2022 2023 --workers 3
python -m tools.m8_panel --years 2024 2025 2026 seconds --workers 3
python -m tools.m8_options
python -m tools.m8_options --coverage
python -m tools.m8_train --years 2021 2022 2023
python -m tools.m8_study development
python -m tools.m8_train --years 2024 2025 2026
python -m tools.m8_study validation
python -m tools.m8_study final
python -m tools.m8_study collect
python -m tools.m8_current
python -m tools.m8_direction > artifacts/model8/direction.json
python -m tools.m8_inspect
python -m tools.m8_risk --model8 artifacts/model8
python -m tools.m8_targets
python -m tools.m8_veto
python -m tools.m8_clock
python -m tools.m8_seconds > artifacts/model8/seconds.json
python -m tools.m8_refit
```

The [independent fit check](../tools/m8_refit.py) rebuilds the predictors and the strike alignment from saved reaction panels and five-minute maps, fits the six years with a second optimizer (BFGS), and reconstructs account decisions. It shares underlying market observations and precomputed trade outcomes. The largest discrepancy in gross forecast was under $0.000019. None of 573,210 entry screens differed. All 57,684 recorded attempts matched on signal identity, side, exit time and running balance across the 81 accounts. Agreement checks the calculations. Predictive accuracy must be assessed separately.

To reproduce the earlier comparison, supply the Model 7 artifacts, then run `python -m tools.m8_losses > artifacts/model8/losses.json` and `python -m tools.m8_risk`. Use the [snapshot protocol](m8-snapshots.md#reproduce) and [source audit](m8-gex-research.md#reproduce-the-archive-audit-privately) for the separate raw archives. Save matched results as `snapshots.json` and the two restored aggregate outputs as `gex-spy.json` and `gex-spx.json`. Rebuild only in a fresh destination containing the expected files.

```sh
python -m tools.m8_report
python -m quant.m8_verify artifacts/model8
python -m unittest discover -s tests -q
```

The report builder rewrites the release manifest. Always verify an existing download before modifying it. The ZIP contains no broker credentials or order authority. No live system is started by any of these commands.
