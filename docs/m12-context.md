# Models 11 and 12 · What could be observed at a swing return?

The [context builder](../quant/m12_context.py) reads the market again at each decision. A swing high approached from below has direction +1. A low approached from above has direction −1. Signed price movement in the direction of the attack is positive. The pivot price, band radius and typical minute range A stay fixed. Both decisions use the observed mark at their own clock. No subsequent confirmation is needed to retain the initial example.

The [annual learner](../quant/m12_learn.py) gets 43 context fields. The comparison fit keeps the same ES geometry, direction, A and three clock fields. Adding the other 40 fields tests their combined contribution. Both fits share the same opportunity set and delayed execution model. The two shifted-level fields are reserved for a separate comparison and never enter either fit.

## Did the extra measurements help?

**The full model gained about six cents per forced choice over geometry alone.** The [paired study](m12-challenge.md) also found a small positive difference for actual levels compared with shifted ones. Both comparisons include zero in their 95% intervals. The historical sample leaves substantial uncertainty about either advantage.

| 2021–26 comparison, gross USD for one MES | Ordinary difference | Stress difference |
|---|---:|---:|
| Full inputs versus geometry on 223,677 immediate side choices | +0.060 [−0.011, +0.140] | +0.051 [−0.026, +0.139] |
| Actual versus shifted levels on 1,335 matched dates | +0.109 [−0.365, +0.572] | +0.111 [−0.359, +0.570] |

The first row compares protected trades on identical opportunities before either cost screen. The second compares the unprotected move in the approach direction on 5,190 matched groups, as defined below. The [intervals](../artifacts/model12/challenge.json) resample 72 calendar months in 5,000 paired draws. Neither row describes account profit.

## Coverage

The [private panels](../tools/m12_build.py) contain 32,040 first returns used for initial training in 2020 and 223,677 from 2021 through December 11, 2026. Each number below counts initial decisions, including opportunities an account could miss. The partial one-second tapes overlap the main dates and stay separate.

| Usable measurement | 2021–26 | 2026 alone | One-second sample |
|---|---:|---:|---:|
| All initial decisions | 223,677 | 37,008 | 651 |
| At least one earlier test before the first attack | 165,442 | 27,474 | 464 |
| Prior session references | 210,160 | 23,491 | 651 |
| Observed overnight range | 51,049 | 9,927 | 0 |
| First 15 minutes of cash trading | 66,381 | 10,407 | 0 |
| 20-minute volume-weighted price | 199,407 | 21,083 | 650 |
| Relative volume | 205,313 | 22,186 | 651 |
| Relative volume at both pivot and decision | 203,158 | 21,783 | 650 |
| NQ gap since pivot | 223,456 | 36,989 | 649 |
| RTY gap since pivot | 200,521 | 33,719 | 648 |
| VIX change since pivot | 62,536 | 17,437 | 584 |

An overnight or opening range only becomes available after the window ends. A range also requires uninterrupted coverage across the entire window. The [minute archive](m3-volume.md) ends July 31, 2026. [VIX sampling](m2-tape.md) starts July 24, 2023 and includes long stretches of repeated quotes. Missing context leaves the row in place. Unavailable measurements use zeros with availability flags, counts or coverage fractions. These indicators can identify data regimes as well as market states. The separate [ES quality checks](m5-quality.md) can still remove an invalid decision.

## What enters the model?

* **Earlier tests.** Look back up to 90 uninterrupted minutes strictly before the first attack's origin. Require a departure at least A beyond the near edge on the approach side. Count a test on reaching or crossing that edge and a penetration on moving strictly beyond the far edge. Each count needs a new departure before it can increment again. Store log of one plus each count, the available fraction of the window and the fraction of sampled marks beyond the band. This describes prior behavior at the current price area. It makes no claim that the pivot was already recognized.
* **Price and clock.** Measure one-, five- and 30-minute progress in units of A times the square root of minutes. Use the latest mark at or before each lookback boundary in the same segment. Also record the signed balance of one-minute price changes, the change in their frequency versus the preceding four minutes, five-minute range position and root sum of squared price changes relative to A times the square root of five. The clock gives the sine and cosine of session time over 24 hours and whether the decision falls in 09:30–16:00 Eastern, excluding 16:00.
* **Other markets.** At both endpoints require a fresh price change within 30 seconds for NQ and RTY or 90 seconds for VIX. A missing quote, an ES interruption, a single jump above 0.5% in either future or 5% in VIX, or a 180-second freeze breaks continuity. Translate each future's return into points at the starting ES price, subtract the ES move and orient by attack direction. Divide by A times the square root of elapsed minutes, with a one-minute floor. Compare the gap from pivot to decision and the change in gap from the original attack to the return leg so far. VIX contributes its level relative to 20 on a base-two log scale and the direction-adjusted decline in log VIX times 100. The capture clocks cannot establish which market moved first. [Earlier delay tests](m7-micro.md) found little remaining after entry.
* **Completed volume.** Wait until two seconds after the end of the minute. Compare its close with the final ES sample strictly before that boundary, at most six seconds old. A one-second transaction bar ending exactly there also qualifies. Require positive volume, valid OHLC and a close within 1.50 ES points. Use the last five matched minutes and require at least ten matches from the 15 preceding the latest minute. Divide the latest volume by the mean of those available preceding volumes. Record the base-two log ratio and its change since the pivot, the signed latest candle body divided by A and by that ratio, and five-minute volume-weighted signed body as a fraction of range. This is a price and volume proxy. The source supplies neither verified publication times nor aggressor direction.

Price, peer and volume inputs are clipped to [−4, 4]. The model uses the same clipping in training and evaluation.

## Do chart references matter?

A level is near if it falls inside the frozen pivot band, including its boundaries. Count at most one vote from each of four families.

1. [Prior session and week](../quant/m3_daily.py) highs and lows, prior observed close, overnight high and low from 18:01 through 09:29, and the opening 15-minute cash range.
2. Previously completed daily simple and exponential averages over 9, 20, 21, 50, 100 and 200 observed sessions and simple averages over 20, 50 and 200 consecutive sampled minute closes.
3. A trailing 20-minute estimate of volume-weighted price using each matched minute's mean high, low and close, weighted by volume. All 20 minutes must qualify.
4. Multiples of 25 ES points around the pivot.

Publish intraday references two seconds after their final minute ends. At each decision record whether any family is near, the number near, the directional pivot distance from the volume-weighted price and the nearest outside reference in each direction measured from the pivot. Distances stop at eight A, including when no closer obstacle was observed. The sampled minute averages survive the end of external volume coverage.

The comparison translates all references upward by three A on even calendar date ordinals and downward by three A on odd ones. Among 223,677 initial decisions, 70,044 were near a real map reference, 53,825 near a shifted reference and 14,936 near both. The [matched diagnostic](../tools/m12_challenge.py) keeps only one-map visits with an uninterrupted delayed-entry markout through ten minutes from first return. Compare following the attack within the same session date, direction and cash-hours status. Average paired groups within date, then weight dates equally. These hypothetical gross returns overlap. The two maps differ in density near the pivot and the test cannot isolate a causal effect of a particular reference.

## Replaying prefixes

The [unit tests](../tests/test_m12_context.py) exercise delayed publication, the one-second boundary, stale and missing inputs, reflected prices, historical test counts, level families and interruptions. Run `python -m unittest tests.test_m12_context` with the research dependencies.

For a private check we replayed January 27 and February 6, 2020, November 18, 2021, February 16, 2022, November 21, 2023, January 2 and April 23, 2024, and December 11, 2026. We also checked the 22 available paired one-second files. Before roll or minute-quality screening, the [swing detector](../quant/m12_swing.py) produced 2,233 stage rows on the eight main dates and 1,450 across 21 nonempty second files. On each nonempty date take ten evenly spaced row indices from first to last, rounded down. At each selected trigger retain only decisions and tape marks through that clock and bars ending at least two seconds earlier. Rebuilding context produced **identical values at all 290 cutoffs**, including the shifted controls. This checks timing relative to the supplied archives. Historical revisions and original feed delays remain unknown.
