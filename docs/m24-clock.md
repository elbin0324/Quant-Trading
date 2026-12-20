# V24 · A sweep does not always survive a change of feed

**The one-second series reaches the original sweep threshold on 39 of 48 matched decisions.** The 48 are drawn from 94 signals on the 36 dates in the [earlier comparison](m21-clock.md). They span 20 dates. Of the other 46 signals, 17 fall outside the fine recording for that date and 29 lack the exact second within its span.

[Plan](m24-plan.md) · [Clock evidence](../artifacts/model24/clock.json) · [Calculation](../quant/m24_clock.py) · [Synthetic checks](../tests/test_m24_clock.py)

The snapshot archive supplies the original range extreme, outward direction, risk and breach time. At that second, the ES trade close on the finer series differs in price from the original observation 34 times. A matching price is unnecessary for a threshold crossing. Observing a qualifying price at that second also cannot establish the first crossing on a different feed.

## Could the position still be reviewed?

Retain every matched decision, even when the alternative mark misses the threshold. Run the unedited standing instructions using each tape's own entry and observations. On each tape look for the first observation 60 to 69 seconds after the decision. The review requires an earlier entry and uninterrupted observations through the review. An exit trigger observed at or before that instant blocks a discretionary change, even while the sale is in flight.

The full one-second series, original snapshots and one-second series thinned to snapshot timestamps all have a review observation in the time window for the 48 decisions. The full series reaches that observation at a different second in four comparisons with each reference. Eligibility still depends on the path.

| Delay | Reference compared with full | Both eligible | Full only | Reference only | Neither | Gain differs among both eligible |
|---|---|---:|---:|---:|---:|---:|
| 6 s | Original | 35 | 1 | 4 | 8 | 28 |
| 6 s | Thinned | 36 | 0 | 1 | 11 | 2 |
| 12 s | Original | 35 | 0 | 3 | 10 | 26 |
| 12 s | Thinned | 35 | 0 | 0 | 13 | 2 |

Gain here means the signed mark change from each tape's own delayed entry to its review. On the 35 positions eligible on both full and original tapes under each scenario, the mean absolute discrepancy is 1.66 ticks at six seconds and 1.97 ticks at twelve. A changed state may lead to a different model choice. This comparison keeps the standing orders intact and does not predict new choices for the alternative marks.

The model uses elapsed time from entry to review. In this subset every eligible review on the full one-second tape is exactly 54 seconds after entry under ordinary delay (36 observations) and 48 seconds after entry under stress (35 observations). Comparing those ages with the [priced ordinary training reviews](../artifacts/model24/reviews.csv.gz) in years before each signal, all 36 ordinary ages are inside the historical range. All 35 stress ages fall below it. This limitation persists on the higher-frequency observations.

## How much does the standing trailing outcome change?

All 48 outward directions have uninterrupted paired outcomes under the standing trail. Gross differences use quarter-point ticks and subtract the reference result from the full one-second result. The small signed total at six seconds conceals offsetting changes.

| Delay | Reference | Exit second changed | Trigger second changed | Gross changed | Mean absolute ticks | Total signed ticks |
|---|---|---:|---:|---:|---:|---:|
| 6 s | Original | 43 | 38 | 37 | 4.90 | −1 |
| 6 s | Thinned | 33 | 28 | 27 | 2.94 | +49 |
| 12 s | Original | 43 | 38 | 43 | 5.56 | −91 |
| 12 s | Thinned | 36 | 31 | 31 | 3.21 | +30 |

Nine of these directions fall on the March–April pilot with some MES trade closes. At each delay only five have an MES close at both exact endpoints of the full ES trailing path. Replacing the two prices while holding the timestamps fixed changes four gross moves at six seconds and three at twelve. This small sample cannot establish the cost of crossing the market, attainable size or fills.

These hypothetical positions can overlap. They do not alter the funded experiment. To regenerate the evidence with the private inputs, use `python -m tools.m24_study clock` after generating the study tables. The public `clock.json` records the observed review intervals and moves, the unchanged paths and the counts above. The shared verifier checks their consistency with the registered dates and original scenarios.
