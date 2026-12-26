# V20 · Reproduce the system review

The [dashboard](../artifacts/model20/report.html) runs as a single HTML file. Open it locally after extracting the ZIP. Use **Explore retests** to compare visits and nearby levels, **See a missed stop** for a timing counterexample and **Replay** for historical accounts. The episode candles are explicitly artificial. Nothing in the dashboard submits an order.

The ZIP includes source and V14–20 derived evidence. The Git bundle contains source, tests, plans and documentation. To restore the history separately use `git clone -b main futures-model20.bundle futures-source`. Neither package includes raw exchange archives, account data, a Python environment or an activated feed. Some older reports and links outside this range require prior releases.

## Verify without market access

Use the extracted ZIP's root directory and an isolated Python 3.11+ environment with an Eastern timezone database. The research dependencies are pinned in [pyproject.toml](../pyproject.toml). Installing dependencies uses the package index. IBKR support here is for offline decoder tests.

```sh
python -m pip install -e ".[research,archive,ibkr]"
python -m unittest discover -s tests -p 'test_m20*.py'
python -m tools.m20_verify
```

The last command checks the V20 manifest and independent historical evidence, reconstructs the saved V17 coefficient equations, verifies the ES contact and minute comparisons using the released derivatives, repeats the annual rank diagnostics and paired resampling, and regenerates the artificial examples in memory. It compares the historical account arrays, account diagnostics, rank estimates, repeat visits and timing example inside the report. Small floating-point tolerances apply to numerical comparisons. Run Python without optimization so the standard-library evidence assertions remain enabled.

The manifest protects against changed files, subject to trusting its own source. Neither these checks nor a matching checksum can establish the authenticity, completeness or order of the underlying observations. Verify V16–18 independently using the [historical instructions](m19-run.md). To serve the report locally, run `python3 -S tools/m3_preview.py --current 20` and visit [the V20 page](http://127.0.0.1:3000/model20/).

## Explore or rebuild

```sh
python -m tools.m20_replay --fixture
python -m tools.m20_eligibility --check
python -m tools.m20_context --check
python -m tools.m20_evidence --out artifacts/model20
python -m quant.m20_forecasts
python -m quant.m20_selection
python -m tools.m20_report
python -m tools.m20_verify
```

The first command outputs an intentionally absent session and two invented partial dates. The two checks read packaged evidence only. Omitting `--check` on the eligibility or context tools requires private local source archives and rebuilds derived observations. The evidence, forecast, selection and report commands overwrite generated results. The report rebuilds V17–19 dashboards and their manifests too. Run verification on an unmodified copy first.

## Inspect local paper recordings

The replay accepts the default [read-only recorder](m4-capture.md) CSV format with ES Last and MES BidAsk for the same expiry. The [updated guard](m20-guard.md) rejects certain malformed batches and transient status problems. The file alone cannot authenticate continuity, release time or execution. A two-book recording without ES transactions cannot supply this strategy. Read the [calendar rules](m20-calendar.md) for restart and stale packet treatment.

```sh
python -m tools.m20_replay --capture data/paper-a.csv data/paper-b.csv --start 2027-01-04 --end 2027-01-08 --out audit.json
```

The dates are an example and use Eastern session labels. Specify the intended observation window before analysis. Use existing read-only files and a new private output path. The command neither starts the recorder nor connects to IBKR. A file that changes between checksum passes, an unsafe join or a window with no completed scheduled observations raises an error. The hashes identify supplied files in argument order.

- **coverage** lists scheduled, missing, partial, roll and closed dates. Even complete paired packet coverage is not proof of feed health.
- **baseline** preserves the conditional sampled V19 strategy, cash, exits and funding checks. Prices are quarter-point ticks and money is USD cents. Empty placeholder dates carry no inferred trade result.
- **journal** traces level formation, reservations, trigger order, receipt skew, availability and first interruptions. **execution** checks the actual packets against the sampled timeline and labels unresolved or ambiguous observations.
- **economics** separates midpoint movement after entry from spread, stress and fees. It reconciles known cash without estimating period returns. **live_eligible** stays false.

Use short recordings for the current in-memory audit. A high-rate multi-month tape may exhaust memory. An eventual streaming implementation must retain prior cash, locks and the declared calendar. Running separate accounts on each date and adding results would change the experiment.
