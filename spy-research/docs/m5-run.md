# Reproduce or inspect Model 5

## Review without market data

Extract the private ZIP and open [the interactive report](../artifacts/model5/report.html). The account is simulated and trading is disabled. No brokerage connection, libraries or internet services are needed to view the local file. If the browser restricts local pages, use Python 3.11+ from the extracted project root.

```sh
python3 -m quant.m5_verify artifacts/model5
python3 tools/m3_preview.py --current 5
```

Visit [Model 5](http://127.0.0.1:3000/) or [Model 4](http://127.0.0.1:3000/model4/). Use Ctrl+C to stop. The ZIP includes the sealed review files for each. The Git bundle includes source and history. It omits generated artifacts. The server exposes only verified dashboards.

Each strategy has its own account. The default is the unqualified combination frozen before the final comparison. Select the reweighted mix to inspect skipped forecasts. The final 2025–26 ledger starts fresh. Selecting a single year rebases cash to display that year’s change. The 2026 archive ends December 11. All times in the review use Eastern time. Session seconds in [the ledger](../artifacts/model5/final.csv) start at 18:00 the prior evening.

The viewer includes 2,333 detailed trade replays from the original mix, the activity comparison and the raw average. Other rules share those traces where the trade identifiers coincide. Long charts thin the middle observations for display. Exit comparisons and prior-visit counts use all selected trades with available alternatives, including trades without charts. A different exit could block the next entry. Treat those comparisons as diagnostics.

The standalone [verifier](../quant/m5_verify.py) checks hashes, the frozen source selection, 26 fitted model cutoffs, calibration weights, shared forecast offsets, ordinary trade ledgers, eligibility for selection and final hurdles. The hashes detect changes relative to the supplied manifest. They cannot authenticate the source feed or reconstruct omitted data. Private model fitting, all-path stress replays and confidence interval estimation require the inputs below.

## Rebuild from private inputs

Use a clean checkout without generated Model 5 output. Prepare the [earlier inputs](m4-run.md#build-on-the-private-inputs), including the ES tapes, separate one-second sample, minute volume, options, macro calendars and NQ flow. Provide the Model 4 benchmark files `artifacts/model4/final.csv` and `artifacts/model4/final.json` from the release or the earlier study. Keep vendor data private and follow its terms. No IBKR connectivity is needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,archive,ibkr]'
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s tests -q
python -m quant.m5_events --workers 3
python -m quant.m5_panel --workers 3
python -m quant.m5_train --through 2023
python -m quant.m5_study dev
python -m tools.m5_density > artifacts/model5/density.json
python -m quant.m5_train --through 2024
python -m quant.m5_study freeze
cmp docs/m5-selection.json artifacts/model5/selection.json
python -m quant.m5_train --through 2026
python -m quant.m5_study test
python -m tools.m5_accuracy > artifacts/model5/accuracy.json
python -m tools.m5_fixed > artifacts/model5/fixed.json
python -m tools.m5_ablation > artifacts/model5/ablation.json
python -m tools.m5_prefix
python -m tools.m5_exit_check --workers 2
python -m tools.m5_replay
python -m quant.m5_report
python -m quant.m5_verify artifacts/model5
```

The original study committed the [plan](m5-plan.md) before results, the [weight revision](m5-revision.md) before validation and the [selection record](m5-selection.json) before the final run. An existing frozen run cannot be overwritten by another freeze. A new environment, dependency, serialization change or revised input can produce a different digest. Keep the original decision record intact. Run changed experiments in separate checkouts with their own saved decision record before any final comparison. The later [feature diagnostic](m5-ablation-plan.md) uses only development years.

## Independent checks completed on the private inputs

| Check | Coverage | Result |
| --- | --- | --- |
| [Reconstruct input prefixes](../tools/m5_prefix.py) | 19 cuts on four dates, 345 event rows and 977 regular training rows | Matched |
| [Replay long and short paths](m5-exits.md) | 1,569,062 paths and 6,864,842 saved fields | Matched |
| [Rescore in reordered batches](../tools/m5_replay.py) | 166,457 forecast pairs from 2021–26 under both weighting methods | Matched |
| [Rebuild account choices](../tools/m5_replay.py) | 43,282 attempts including all four cost and latency settings | Matched |
| [Compare sides at fixed entries](m5-fixed.md) | All 408 original final trades | Matched |

The forecast replay uses the same low-level model functions. A separate loop checks decisions and account balances. The path replay uses the same underlying observations. These checks can catch implementation and packaging mistakes. They cannot exclude errors shared by both calculations, timestamp problems, missing intrasecond fills or overfitting. The [independent clock check](m5-book.md) illustrates the remaining source risk. The study omits broker margin, tax, interest, funding and currency conversion.
