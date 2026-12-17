# Model 2 ES quote sensitivity

This check asks how much the [Model 2](m2-protocol.md) simulations change when buys cross the recorded ES ask and sells cross the recorded ES bid. It uses a second source for eleven daytime sessions already inside the evaluation period. The dates reflect file availability. Signal selection and the original exit decisions still depend on the [Thinkorswim snapshots](m2-tape.md). This exercise cannot establish executable MES fills or supply a new holdout.

## Evidence and clock

[gemminer26/es-tick-data](https://github.com/gemminer26/es-tick-data/tree/2875379a41c2a5a7e7c8e9966ba26ac0e4caa5bd/es_ticks) contains one CSV per weekday, May 1–15, 2026. The checked files matched the Git blob IDs in that revision. The repository provides no explicit data license, upstream attribution, contract month or time zone. Verify rights before use. Keep all source data and converted arrays private. The project includes no raw quote records from this source.

The files have columns `timestamp,last,bid,ask,volume` with local timestamps to whole seconds. Across 10,006,708 rows, 323,533 distinct date-seconds contain trades. All prices are on the quarter-point grid. In every row the last price equals a quoted side. This raises the possibility that the quotes were inferred. There are 9,480,462 one-tick spreads, 526,243 wider spreads and three locked quotes. The widest spread is 39 ticks. The files omit depth, size at the touch, quote-only updates, exchange timestamps within the second and a verifiable ordering of ties. Trade volume cannot establish the quantity available to another trader.

Treat the source clock as Chicago time, one hour behind Eastern in May. For each date and each integer shift from −5 to +3 hours, compare each Thinkorswim ES snapshot with the last source trade strictly before it, within four seconds. Adding one hour gave the smallest mean absolute difference on all eleven dates. It gives 0.41–1.02 ticks a day except on May 13, when the difference averages 17.37 ticks. The May 13 snapshot ES and NQ prices remained unchanged from 03:22:01 until 11:15:02 Eastern. Keep the day in the test. The comparison supports the clock assumption without establishing that both feeds used the same contract.

Observed clocks start at 06:00:00 and end at 15:59:58 or 15:59:59, equivalent to 07:00 through just before 17:00 Eastern. Add 25,200 to local seconds after midnight for seconds since 18:00 Eastern the previous evening. The sample misses the overnight session.

## Fixed schedule

With the research extra installed, point the command to a private folder containing the `YYYY-MM-DD.csv` files.

```sh
python -m quant.m2_quotes /workspace/scratch/m2seconds artifacts/model2/ledger.csv --out artifacts/model2/quotes.json
```

Use the original ledger's `date,s,entry_s,exit_s,side,entry,exit,net,strategy` fields. Count only closed trades in the eleven sessions for `selected`, `ranked` and `first` separately. If the ledger includes `reason`, report cancelled and unresolved attempts separately. Keep the recorded entry and exit clocks even for trades that originally reached a target. Reprice both legs as market orders. Changes can reflect time delay, price movement, source differences and the treatment of target orders as well as spread. There is no re-selection, re-evaluation of the daily loss limit or re-triggering of stops.

For each leg use the first row in file order in the first occupied second strictly after the recorded clock and at most four seconds later. Crossing an equal-second quote might use a print from before the order. File order within the later second is an assumption. Reject locked or crossed quotes without trying a later row. Reject fills outside the original trading segment and exit fills no later than entry. Missing files, absent prints and rejected legs leave the trade unmatched. An unmatched exit after a matched entry leaves exposure unresolved.

Calculate USD 5 per point times the signed change in touch prices less USD 1.22 round trip. The stress case subtracts one additional USD 1.25 tick on each leg. The original ledger's price friction is already represented in its own net result and is never deducted again from the quote calculation.

The JSON gives per-strategy counts and totals. `original_net`, `quote_net` and `stress_net` sum the same matched trades, with null totals if none match. `reasons` counts rejected legs and overlapping fills. Each trade includes the scheduled clocks, status, lag in seconds and number of prints in the chosen second when available. Missing observations may concentrate in particular trading conditions and bias comparisons.

## One-second replay input

`quant.m2_quotes.one_second(folder, day, tos)` returns an array in the same column order as the Model 2 tape, with session second, ES, NQ, RTY and VIX. Pass a directory as a `Path`, an ISO date and that session's cleaned Thinkorswim array. At second t the last ES trade in second t−1 becomes available. A second without a new ES trade produces no row. The other fields use only the latest snapshot in [t−4, t), preserving optional missing values. A recent capture timestamp cannot rule out a frozen price. Across these eleven files, 322,707 rows survive the join and session-end cutoff before the simulator applies its trading segments. This input can test sensitivity to the observation rate. It still shares the other markets and calendar dates with the original study.
