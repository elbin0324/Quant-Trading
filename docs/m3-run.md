# Running Model 3

Model 3 is a local historical replay and decision engine. It has no account access or order routing. The primary rule stayed flat and the rank-only experiment lost money. The files in the private release include an offline dashboard, 144 saved fits, simulated trades, trace excerpts, verification code and research notes. Keep the package private. No market data purchase is necessary to inspect the results.

## Inspect and verify

Open [the report](../artifacts/model3/report.html) in a browser. If your browser blocks local files, use the HTTP viewer below. The year filter changes the portfolio summary. Family and hour filters narrow the trade explorer. The full-model rule can show zero trades. Use **Rank only** to inspect the hypothetical trades and select prior visits, nearby levels and forecast components. See [two examples](m3-examples.md).

In the project folder, run the following with Python 3.11 or newer. The verifier and local report viewer use the standard library.

```sh
python3 -m quant.m3_verify artifacts/model3
python3 tools/m3_preview.py
```

The viewer serves [the report](http://127.0.0.1:3000/) and [the offline download](http://127.0.0.1:3000/download). Stop the viewer with Ctrl+C. The verifier checks release integrity, chronology and accounting. Its hashes protect against accidental changes and provide no independent validation of the source markets.

## Replay the one-second clock

The following commands require private inputs in the data directory. A replay receives one call per elapsed second, either with a fresh quote or with no mark. A missing second cannot confirm a break, fill an order or trigger a stop. Compare the [detector](../quant/m3_engine.py), [stream monitor](../quant/m3_watch.py) and [batch simulator](../quant/m3_evaluate.py).

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,archive,ibkr]'
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s tests -q
python -m quant.m3_watch --day 2021-05-12 --activity
python -m quant.m3_watch --compare --workers 3
```

Omit `--activity` for the positive-forecast rule. The day command emits JSON on decisions and fills. The clock reads one futures session up to its scheduled close. The comparison command is specific to this release, which has no unresolved activity fills and no qualifying positive forecasts. It replays every observed evaluation session and checks order times, geometry, forecasts, fills, P&L and observed excursion fields against the batch ledger. The audit matched 102,517 opportunities and 3,725 attempts across 119,977,200 clock seconds. The study did not have that many price observations.

## Rebuild from private source files

Use a fresh working directory with the same source code and downloaded inputs. Keep the source files local. Check redistribution and usage rights for each source. The supplementary exports lack reliable evidence of licensing or point-in-time publication. The complete rebuild requires the market inputs and research packages. A package containing the research results alone cannot recreate raw exchange observations.

1. Prepare the original [snapshot archive](m2-tape.md) as `data/tos.zip`. Prepare the [SPY price and option history](sp-source.md), [2026 SPY extension](v1-bars.md) and [2026 option extension](v1-chains.md) under the filenames in `quant/v1_panel.py`. The lagged maps depend on the trading calendar and the preceding books.
2. Obtain the [annual ES minute series](m3-volume.md) in `data/es-annual` and the [dated 2019 and second exports](m3-sources.md) in `data/extra-tapes`. The research sources include hashes and coverage caveats. Preserve the session dates and units.
3. Run the commands below from the repository root. The extraction steps require fresh destination directories. The minute analysis takes several minutes. Repeat event generation after changing an input or rule. Compare numeric results because machine-level rounding and compressed bytes can differ.

```sh
python -m quant.m2_tape data/tos.zip data/m2
python -m quant.m3_context data/tos.zip
python -m tools.m3_volume_check data/es-annual --out data/m3bars
python -m tools.m3_sources data/extra-tapes --tos data/m2
python -m tools.m3_minute
python -m quant.m3_replay
python -m quant.m3_replay --seconds
python -m quant.m3_train
python -m quant.m3_evaluate
python -m quant.m3_report
python -m quant.m3_verify artifacts/model3
python -m quant.m3_watch --compare
python -m tools.m3_reaction
python -m tools.m3_diagnose
```

The final two commands compute the [reaction forecasts](m3-reaction.md) and the [post hoc failure diagnostics](m3-diagnosis.md). Only the evaluation step uses outcomes to simulate the daily portfolio after a decision. Training uses outcomes strictly before its prediction quarter. The replay writes hypothetical labels under each alternative, separate from the feature dictionary. Neither managed risk nor a positive historical mean would guarantee trading profits.
