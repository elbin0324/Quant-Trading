# Model 8 · Did intraday SPY concentrations help at ES levels?

## Protocol fixed before pairing any outcomes

This is an independent, descriptive check of the [X hypothesis](m7-hiesinger.md). It uses archived intraday chains and the [rebuilt ES levels](m8-plan.md). It fits no model, reads no Model 8 predictions and cannot select a trading policy.

1. **Sample.** Use the [SPY files](m8-gex-research.md) from September 10 through December 11, 2026, restricted to scheduled full sessions. Use the first qualified reaction per independent price contact, breaking ties in the order sweep, rejection, break, retest. Both contact and trigger must occur during 09:30–16:00 Eastern. Break and retest follow the approach. Sweep and rejection reverse it. Apply the ordinary delayed symmetric Model 8 payoff for one MES on ES marks, $3.72 per round trip. A cancellation earns zero, an unresolved outcome is counted and omitted. Retain all other observations, including overlaps.
2. **Availability.** Read the timestamps inside each file. Use the later of feed and capture time plus 60 seconds, strictly before the contact. Treat time-zone-naive feed times as UTC with a 15-minute market-data delay and offset-aware feeds as current, following the independent spot checks. The delay only **ages** the market observation. It never makes the file available earlier. Take the newest two available observations by market time in the same cash session and feed regime. Reject a latest market observation older than 35 minutes or a pair outside 5–30 minutes apart. Do not search for another pair when a map fails.
3. **Concentration.** Separate same-day and 1–7 calendar days to expiry. Compare identical SPY expiry, strike and right keys within 1% of the newer snapshot's spot. Require unique series, both rights at both times, nonnegative open interest, out-of-the-money implied volatility of 3% through 300% at each observation and at least five distinct strikes. Use one volatility per strike and expiry from the put below spot or the call otherwise. Recompute [zero-carry gamma](../quant/sp_gamma.py) using a 16:00 Eastern expiry and a 365-day year. Sum calls and puts, multiplying unit gamma by open interest and spot squared for a 100-share contract and a 1% move. Require a positive total for each map. Choose the largest unsigned strike, lower strike on a tie.
4. **What changed.** Reprice the earlier book at the latest observation's spot and clock. Then refresh volatility and finally open interest. At the repriced book's peak, hold the strike and contract set fixed through all four measurements. Report how much comes from spot and time, from refreshed volatility and from recorded open interest. Compare using the latest map with using the repriced earlier book. The test measures information in the updated snapshot. It cannot infer dealer trades.
5. **Primary comparison.** Project each strike into ES points as ten times strike plus the median ES minus ten times SPY in the minute strictly before contact, using [the Model 3 quality checks](../quant/m3_context.py). Round to the nearest ES tick. Freeze this conversion at contact. Count a peak as near when it lies within one contact ATR of the level's center. Pair each near event with the latest earlier unused far event from the same session within 60 minutes, requiring the same reaction family (continuation or reversal), conventional direction and a ratio of larger to smaller planned barrier at most 1.5. Require the earlier trigger before the new contact. Never match on realized outcomes.
6. **Controls.** On every eligible trigger compare taking the conventional side, taking it only near the repriced peak and taking it only near the latest peak. Give skipped trades zero and divide by all matched opportunities. Also show the secondary diagnostic of following the conventional side only when it points toward the frozen peak from the trigger mark. The peak never becomes a profit target.
7. **Uncertainty.** Report mean net contribution and gross divided by planned stop dollars. Bootstrap whole sessions 5,000 times with replacement, seed 8017, using identical draws within a paired comparison. Report 2.5th and 97.5th percentiles only with at least five contributing sessions. Separate late and earlier feed regimes. Repeated paths and overlapping trades preclude treating these numbers as account returns. The data and selection rules cannot establish a live edge.

## Results

**Keep these inputs out of the trading rule.** A conventional reaction at a same-day concentration earned $6.20 on average in the matched sample. A similar reaction away from that concentration earned $6.28. Just 31 pairs qualified. The confidence interval allows a meaningful advantage in either direction.

| Expiry and feed | Pairs / dates | Near net | Far net | Difference and 95% interval | Difference in gross / planned risk |
| --- | ---: | ---: | ---: | ---: | ---: |
| Same day, both feeds | 31 / 20 | +$6.20 | +$6.28 | −$0.08 [−$15.63, +$18.70] | +0.014 |
| Same day, delayed | 22 / 14 | +$19.92 | +$19.58 | +$0.34 [−$19.01, +$25.15] | −0.004 |
| Same day, later feed | 9 / 6 | −$27.33 | −$26.22 | −$1.11 [−$31.09, +$26.67] | +0.057 |
| 1–7 days, both feeds | 11 / 7 | −$30.20 | −$30.54 | +$0.34 [−$59.78, +$40.83] | −0.006 |
| 1–7 days, delayed | 9 / 6 | −$34.83 | −$28.30 | −$6.53 [−$76.72, +$42.66] | −0.124 |
| 1–7 days, later feed | 2 / 1 | −$9.345 | −$40.595 | +$31.25 | +0.526 |

All figures are per paired opportunity. Dollar and risk-adjusted comparisons can have opposite signs because stop widths vary. The intervals preserve simultaneous and overlapping outcomes within a date. They omit uncertainty about the sample, publication times and the choice of test. Matching always uses an earlier control, so trends within the hour can still matter.

### Did an updated book change the decision?

The following averages count **all** resolved opportunities in each group, assigning zero to each skip. The latest snapshot removed three qualifying same-day trades and one 1–7 day trade relative to simply repricing the prior book. It added none. **All four differences came from the older, delayed feed.**

| Expiry | All conventional reactions | Only near repriced peak | Only near refreshed peak | Net change per opportunity |
| --- | ---: | ---: | ---: | ---: |
| Same day | 773 at −$6.712 | 86 taken, −$0.205 | 83 taken, −$0.052 | +$0.154 |
| 1–7 days | 843 at −$5.956 | 43 taken, −$0.076 | 42 taken, +$0.021 | +$0.096 |

The smaller deficits mainly reflect fewer trades. Among just the 83 and 42 reactions near the latest peak, mean net was −$0.48 and +$0.42 per trade. The [paired comparison](#results) above asks what a similar opportunity earned away from the peak. As a secondary direction check, the 390 and 415 trades pointing toward the latest peak averaged −$7.15 and −$6.64 per trade. The corresponding averages using the repriced peak were −$7.04 and −$6.84. A forecast of attraction to an exposure level has little support here.

### What made exposure change at the same strike?

Count each distinct pair of captures once within each expiry group. The figures below are mean **absolute** changes at the repriced book's leading strike, in millions of dollars of estimated hedge adjustment for a 1% move. The components can offset each other. The calculation has no observation of who owned the options.

| Expiry | Snapshot pairs | Changes of leading strike after refresh | Spot and time | Implied volatility | Open interest | Total change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Same day | 497 | 10 | $260.24M | $73.88M | $0.00M | $293.17M |
| 1–7 days | 547 | 5 | $26.60M | $13.87M | $0.00M | $33.73M |

Open interest contributed exactly zero at these fixed strikes. Intraday position changes remain unknown. Selecting the strike with the largest repriced value can favor strikes that appreciated as spot moved. The volatility component also includes switching the observed option side when spot crosses a strike. These figures describe this particular construction of a peak.

### Coverage and clocks

The frozen input included 1,661 SPY files dated through December 11. Of 65 scheduled full market sessions in the study window, 53 had an eligible first ES reaction. Among 1,227 reactions, four lacked an archive date, 270 lacked a second available snapshot, 43 failed the pair checks, 65 used observations that were too old and one failed the ES–SPY alignment test. This left 844 reactions on 48 dates for 1–7 days, including one unresolved payoff. Another 71 lacked a usable same-day map, leaving 773 on 47 dates. Neither group had a cancellation.

At contact the latest underlying observation was typically **23 minutes 19 seconds old** for same-day exposures and **22 minutes 55 seconds** for 1–7 days. The older feed's median age was 24 minutes 45 seconds for both. After the feed changed, the medians were 11 minutes 52 seconds and 11 minutes 33 seconds. Only ten dates with usable reactions came from this later feed.

The [source audit](m8-gex-research.md) found filename collisions. This frozen sample excludes 44 later-recovered SPY files through December 11. The source can also map missing open interest to zero. Capture timestamps show when the collector had the file. They cannot establish immediate public access, complete exchange coverage or the absence of later revisions. The same-day chain is sometimes missing in the last hour. The SPY projection, expiry convention and unsigned sums differ from a proprietary SPX dealer exposure estimate. These constraints limit what the test can say about Hiesinger's calls.

### Reproduce

The [aggregate evidence](../artifacts/model8/snapshots.json) includes counts, intervals, the source and panel fingerprints, and the protocol SHA-256 recorded before joining outcomes. The [program](../tools/m8_snapshots.py) checks the text above the results heading against that hash. Use the original private 2026 [panel](m8-panel.md), aligned ES and SPY arrays, and the baseline archive with one ISO date directory per day. Keep the recovered files separate.

```sh
python -m unittest tests.test_m8_snapshots
python -m tools.m8_snapshots PATH_TO_ARCHIVE --output snapshots.json
```
