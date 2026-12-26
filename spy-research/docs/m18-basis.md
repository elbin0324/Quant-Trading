# V18 · Could the ES–MES gap pay for a trade at first contact?

**Only 3 of 74 ordinary paired observations had enough movement in the ES–MES difference to cover the modeled cost, even with perfect foresight.** The approach direction earned money on the observed sample, primarily because the index moved. That is a different economic explanation.

[Plan](m18-plan.md) · [Endpoint comparisons](../artifacts/model18/basis.csv) · [Totals](../artifacts/model18/basis.json) · [Persistence](m18-persistence.md) · [Holding period](m18-hold.md)

## Freeze the clocks

Take the 83 eligible first contacts from the [V15 pilot](m15-cadence.md), arm `one`. Those contacts occurred on 18 of 20 partial nonroll dates between March 9 and April 16, 2026. The sample is the original pilot population, separate from the 23 files in the persistence study. The [calendar and data filters](m3-sources.md) excluded the suspected mixed-expiry week before both studies. The pilot also required an existing scheduled session and excluded two additional roll dates.

At contact t, fix an entry at t + 6 seconds and schedule an exit in advance at t + 600 seconds. Stress changes the entry to t + 12 seconds and keeps the same exit. Use each instrument's transaction close for the **exact** second ending at the requested time. A missing ES row also prevents establishing the pair, even if MES may have traded during that second. Leave the return unknown unless both instruments have prints at both ends.

| Observation | Ordinary | Stress |
|---|---:|---:|
| Modeled round trip | $3.72 | $6.22 |
| Exact entry pairs | 83 | 81 |
| Exact exit pairs | 74 | 74 |
| Complete trades for the comparison | 74 | 72 |
| Unknown | 9 | 11 |

Eight exit seconds lack ES. One more has ES and lacks MES. Two of the stressed entries lack ES. The two markets can move at different instants within the same second. Actual expiry codes, wire order, receipt latency, bids and offers are unavailable. The analysis measures a difference between transaction marks, with a modeled all-in bill.

## What paid for the positive sum?

Define b as ES minus MES in index points. The arrival direction d is +1 on an approach to a high and −1 on an approach to a low. With a $5 multiplier the exact identity is

    MES gross = $5 × d × (ES exit − ES entry) + $5 × d × (b entry − b exit).

| Incoming direction, summed over complete endpoints | Ordinary | Stress |
|---|---:|---:|
| ES movement | +$688.75 | +$901.25 |
| Change in the difference | +$23.75 | +$31.25 |
| MES gross | +$712.50 | +$932.50 |
| Costs | $275.28 | $447.84 |
| MES net | +$437.22 | +$484.66 |

These are separate hypothetical trades, including overlapping positions. On the 72 observations priced at both delays, ordinary MES net was +$403.41. Losing the two strongest ordinary dates removes $411.40 of $437.22 from the original 74. The [follow-up](m18-hold.md) examines the whole ES sample, including visits missing an exact pair. A long or short MES carries the full index risk. There was no hedge to isolate the second term.

## Grant the best possible sign on the difference

Allow either sign in hindsight. Credit overshoots too. The largest gross residual on an observed pair is $5 × |b entry − b exit|. A one-tick change pays $1.25. Three ticks cover the ordinary cost and five ticks cover stress, each by only three cents. Subtract the bill once. Treat simultaneous trades as possible, ignore risk and allow abstention.

| Upper bound on the residual component | Ordinary | Stress |
|---|---:|---:|
| Positive observed opportunities | 3 | 2 |
| Dates with a positive observed opportunity | 3 | 2 |
| Dates potentially positive if every missing case qualified | 8 | 9 |
| Best sum without any minimum, known observations | +$16.34 | +$12.56 |
| Best sum for at least 20 trades, known observations | −$21.90 | −$66.90 |

The ordinary surplus of $16.34 included $15.03 from a single March 27 visit. At that visit the observed difference was fifteen ticks at entry and zero at exit. Its +$18.75 residual coincided with −$81.25 from the common movement. The incoming MES position lost $62.50 before costs. A stale or differently timed print is a plausible source of such a large apparent gap.

To obtain the last row, sort the residuals after costs from highest to lowest. Sum the best 20 or all positive contributions, whichever requires more trades. For any fixed count the highest ranked terms maximize the sum. Adding a nonpositive term cannot improve it. Twenty is just the least count compatible with an average of one trade across these 20 dates. The bound even allows all of them to occur on a single date if available. It does not enforce occupancy, funding or the distribution of daily activity.

**Missing endpoints limit the conclusion.** Suppose all nine ordinary unknowns traded. The best eleven known observations would contribute +$0.33 net. The nine unknowns must then earn more than $33.15 gross in total to make the residual profitable, which requires at least 27 favorable ticks. Under stress, assuming all eleven unknowns traded, the best nine known observations contribute −$13.48 and the missing cases must earn more than $81.90, or at least 66 ticks. These hurdles are specific to trading all the missing cases. Their actual values are unknown. The ranking calculation rules out financing the activity from the difference alone on the known sample. It cannot rule out other outcomes on missing clocks, different clocks, live quotes, a passive order, or directional information.

## Reproduction

Run `python -m tools.m18_basis` with the V15 and V18 release files to reconstruct totals. Run `python -m unittest tests.test_m18_basis` for exact-price availability, both directions, overshoot and an exhaustive small-sample check of the upper bound. With research dependencies and the private [one-second matrices](m3-sources.md), `python -m tools.m18_basis --rebuild` also recreates the derived CSV. Entry and exit differences are in quarter-point ticks, ES less MES. The ES and MES move columns record exit minus entry before multiplying by the arrival sign. A blank denotes missing evidence. The [calculation](../quant/m18_basis.py) checks the identity on each observed pair.
