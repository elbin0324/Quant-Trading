# Model 3 · Why did the rank-only trades lose?

**The entries generated too little directional movement to cover costs.** The simulated brackets lost money even before those costs. These checks were designed after seeing the [results](m3-results.md). They reuse the 3,725 rank-only fills on the ES snapshot series, valued at $5 per point for one MES. The primary rule requiring a positive forecast took no trades. No policy was refitted.

## What happened after entry?

Keep each simulated entry price, time and side. Ignore the bracket and measure movement in the trade direction at the first observation at or after each horizon. Include even the positions already closed by then. A round trip costs $3.72, equivalent to 0.744 points. Even the largest positive mean below, on rejections after 30 seconds, covered only about 7% of that hurdle.

| Entries | Horizon | Complete | Mean signed points | Mean gross USD | Mean net USD [95%] |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 30 s | 3,725 | +0.0062 | +0.031 | −3.69 [−3.97, −3.39] |
| All | 1 min | 3,725 | −0.0156 | −0.078 | −3.80 [−4.19, −3.40] |
| All | 5 min | 3,722 | −0.0433 | −0.216 | −3.94 [−4.68, −3.19] |
| Reject | 30 s | 283 | +0.0539 | +0.269 | −3.45 [−4.31, −2.67] |
| Reject | 1 min | 283 | −0.0795 | −0.398 | −4.12 [−5.02, −3.26] |
| Reject | 5 min | 283 | −0.1369 | −0.685 | −4.40 [−6.49, −2.20] |

The [continuity rules](m3-protocol.md) exclude two five-minute windows at a segment or file end and one at a gap or reset. The 95% ranges resample whole months containing entries 5,000 times. They condition on the observed entries and fitted forecasts. Every gross interval includes zero after adding back the fixed cost. These marks cannot establish executable prices or simulate how different exits would affect eligibility for later trades.

## How does the gross loss reconcile?

Start with the signed move from the signal price to a reference observation. For a target use the sample confirming a trade through the limit. For a stop use the triggering sample. For a timed exit use the actual exit sample, including two cases where a stop was pending. Adjust for the entry fill and each exit convention. The first four rows sum to gross, in USD.

| Component | 1,471 targets | 1,344 stops | 910 timed | All |
| --- | ---: | ---: | ---: | ---: |
| Signal to reference | +26,203.75 | −28,685.00 | +978.75 | −1,502.50 |
| Actual entry versus signal | −1,021.25 | +1,241.25 | +191.25 | +411.25 |
| Limit versus confirmation | −3,867.50 | 0 | 0 | −3,867.50 |
| Stop fill versus trigger | 0 | +170.00 | 0 | +170.00 |
| **Gross** | **+21,315.00** | **−27,273.75** | **+1,170.00** | **−4,788.75** |
| Round trips | −5,472.12 | −4,999.68 | −3,385.20 | −13,857.00 |
| **Net** | **+15,842.88** | **−32,273.43** | **−2,215.20** | **−18,645.75** |

The first observed stop triggers were already $1,961.25 beyond the planned stops in aggregate. That loss is included in the first row. The subsequent delay recovered $170 on balance, leaving $1,791.25 lost relative to the stop levels. Moving the fill back to the trigger would still leave the initial overshoot.

On targets the [fill rule](m3-exits.md) requires at least one tick through the limit. The gap between the limit and confirming sample averaged $2.63 per target. A resting order could already have filled at the limit by that sample. Crediting the better print would assume an opportunity the data cannot establish. All adjustments hold exit events fixed and measure accounting differences only.

## What did rank favor?

[Rank](m3-fit.md) divides forecast net dollars by planned dollar risk. A wider stop can improve the ratio even as expected dollar losses grow. The model selected structure on 3,716 of 3,725 fills. Within this ledger, pool all quarters and compare the 931 highest and lowest ranks. Distances are mean points from the signal. Both dollar columns are means per fill.

| Group | Fills | Stop distance | Target distance | Forecast net USD | Realized net USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Highest ranks | 931 | 5.71 | 5.02 | −5.77 | −4.85 |
| Lowest ranks | 931 | 3.00 | 3.15 | −4.83 | −4.80 |
| All | 3,725 | 4.07 | 3.79 | −5.19 | −5.01 |
| Magnet | 2,290 | 4.16 | 3.51 | −5.23 | −5.14 |
| Reject | 283 | 3.98 | 3.05 | −5.13 | −4.39 |

On 2,257 entries the planned target was closer than the stop. At 88 actual fills the remaining signed distance to the limit could no longer cover costs. These groups mix quarters and volatility regimes. The comparison does not identify the effect of widening a stop.

## How stable was the positive one-second result?

Only 47 of 58 ES fills had completed MES counterparts, on 21 dates. ES determined selection and cooldowns. Ranked separately by each series' daily net, the strongest dates were March 13 and March 23, 2026 in opposite order, then April 2 for both.

| Matched path | Total USD | Omit best day | Omit best two | Omit best three | 95% range for mean USD per trade |
| --- | ---: | ---: | ---: | ---: | ---: |
| ES | +133.91 | +73.82 | +14.98 | −38.86 | [−3.29, +8.30] |
| MES | +138.91 | +76.32 | +16.23 | −38.86 | [−3.30, +8.52] |

The ranges resample all 21 matched dates as blocks 5,000 times. Dropping winning days illustrates concentration. It is a deliberately adverse sensitivity check. The short overlapping sample gives little precision about future returns.

Run `python -m tools.m3_diagnose` from the repository root after [rebuilding the replay](m3-run.md). The [script](../tools/m3_diagnose.py) reads `data/m2/*.npy`, the `activity` ledger in `artifacts/model3/ledgers.json.gz` and `artifacts/model3/seconds.json`. It verifies each fill's gross and net arithmetic and prints the diagnostics as JSON. Both resampling checks use seed 310.
