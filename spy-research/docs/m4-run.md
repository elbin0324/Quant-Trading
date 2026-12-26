# Running the level-reaction study

This is a private historical research prototype. All positions are simulated. It reads neither IBKR credentials nor account balances, and sends no orders. Cash starts at USD 30,000, one MES contract per position. Leverage, interest, taxes, currency conversion, margin and liquidation by a broker are outside this model.

## Review the release

Open the [interactive report](../artifacts/model4/report.html). If local HTML files are blocked, run the viewer below from the extracted package and open [the local review](http://127.0.0.1:3000/). All three commands use the standard library on Python 3.11 or newer.

```sh
python3 -m quant.m4_verify artifacts/model4
python3 -m tools.m4_review
python3 tools/m3_preview.py --current 4
```

The server returns the verified report only and optional older dashboards if present. Stop it with Ctrl+C. Each policy has its own account, so adding their returns would double count alternative trades. The reported year slices preserve activity from their parent simulation. Rebased equity displays start at $30,000. January 2025 starts a new account. The development and final ledgers list each selected attempt. The original portfolio is evaluated chronologically, and the diagnostic policies remain visible even if they outperform it.

The packaged SHA-256 manifest detects changes relative to the local release. It cannot certify the source markets. The development selection links 24 historical fits and exact source modules. The full release has 36 JSON parameter files across 12 half-years. Original vendor files and private row caches stay outside the release.

The second command cross-checks all 2,575 distinct trade traces in the report with the ledgers and prints the [diagnostics](m4-results.md), including model disagreement, previous visits, monthly totals and exits on identical entries. The report keeps the observations around contact, entry and exit. Long traces retain every sixth sample through the middle. The raw replay uses the full underlying paths.

## Optional measurement of new quotes

The [paper recorder](m4-capture.md) is separate from the study. It was tested offline. No connection or market data subscription is needed to inspect the historical release. With a private CSV captured by that recorder, use the command below to measure coverage.

```sh
python3 -m quant.m4_quotes path/to/capture.csv
```

The [quote check](../quant/m4_quotes.py) reads one dated contract pair. At each whole UTC second through the final receipt it takes the last packet of each type from the *preceding* second. Packets arriving at the boundary enter the next interval. Both source times must be at most three seconds old and no later than the boundary. No backfill or interpolation is used. A gap increases the missing count. The first interval can be partial, and the final incomplete interval is discarded.

The output separates paired, ES only, MES only and empty intervals. The cost fields use quarter-point ticks. A positive buy difference means the displayed MES ask was above the last observed ES trade. A positive sell difference means the bid was below that trade. Both differences include timing and cross-contract effects. Their sum is the displayed spread at that instant. These seconds are unrelated to the historical entry decisions. The check measures quote quality and cannot establish fill probability, queue position or strategy performance.

## Build on the private inputs

The working directory here is the directory containing `pyproject.toml`. The release supports inspection without sourcing data. To reproduce the study from the beginning, use a fresh checkout and prepare the private inputs from the [earlier tape and option pipeline](m3-run.md#rebuild-from-private-source-files) through the generation of `data/m3bars`, `data/m3_second`, `data/m3aux` and `data/m3walls`. Model 3 fitted parameters and outcome caches are unnecessary. Preserve the source selection, dates and usage restrictions. Additional commands require internet access when source files are missing.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,archive,ibkr]'
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m4_macro data/m4sources --fetch
python -m tools.m4_flow data/nqsource --fetch
python -m unittest discover -s tests -q
python -m quant.m4_replay --stage dev
python -m quant.m4_train
python -m quant.m4_study dev
python -m quant.m4_study freeze
python -m quant.m4_replay --stage test
python -m quant.m4_replay --stage seconds
python -m quant.m4_train --end 2026
python -m quant.m4_study test
python -m tools.m4_parity
python -m quant.m4_evidence
python -m tools.m4_followthrough
python -m tools.m4_forecasts
```

Use a new run directory after code or data changes. The original [selection record](m4-selection.json) applies to the original release. A change in dependencies, serialization, platform or source revisions may produce different hashes. A research rerun should retain its own record and compare outcomes. Never reuse a frozen result for a different model.

The parity check reconstructs geometry and scores each stored decision from frozen parameters, then steps the original ES observations for every selected position. It does not prove that the historical input was available at a specific instant. Tests separately check future perturbation, missing data, order timing and cash calculations.

## Market inputs and their limitations

- [Source notes](m4-data.md) cover the volatility term structure, scheduled releases and costs. Release clocks are used only after the event, with no surprise values. The preceding common Cboe close is assumed available by the next session. VIX is distinct from implied volatility in an individual SPY chain.
- The [NQ source](https://github.com/AllenHegmann999/nq-futures-stats-research/blob/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/DATA.md) supplies classified buy and sell volume for Nasdaq futures. The [converter](../tools/m4_flow.py) verifies both hashes, timestamp uniqueness and delta arithmetic. It extracted 2,437,203 minutes. Only 15 consecutive complete minutes ending at least two seconds earlier are usable. Require the last close within 0.3% of the current NQ mark. There is unclassified volume, and from April 30, 2026 the source uses a price-change estimate flagged separately. NQ flow measures a related instrument. ES pressure itself is a sampled proxy.
- Prior cash value approximates where volume traded using each minute's high, low and close average rounded to half a point. Starting at the most heavily weighted bin, grow into the heavier neighbor until at least 70% of volume is included. The map also receives prior cash high, low and close. Normalize activity and range against 20 earlier sessions at the same five-minute time of day. The annual source ends July 31, 2026. Later daily history relies on sufficiently covered snapshot minutes, with an explicit proxy flag. The profile is approximate and lacks individual volume at each price.
- The ES replay uses irregular snapshots, usually about three seconds apart, in scheduled full sessions. The detector reacts on fresh observations between minute closes. Sampled paths can miss intervening stops or short visits. A separate one-second check uses [partial paired ES and MES samples](m3-sources.md) and shared observation times. It only compares matched closed positions and omits the quarantined roll week. Neither source supplies executable MES bid and ask queues. Options levels are repriced, lagged, unsigned SPY concentrations with [limited availability](m3-protocol.md), not observed dealer exposure.
