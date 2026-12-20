# V14 · What was known when ES reacted at a level?

The [direction model](m14-learn.md) tests whether an ES reaction means something different outside the previous US cash range, after an overnight move or when Nasdaq and Russell futures agree. The [detector](m13-signal.md) still supplies the decision time. These measurements never delay the decision or open a trade on their own.

Each training year has two kinds of observations. The [half-hour grid](m13-grid.md) provides ordinary market conditions. A confirmed reaction supplies the same market measurements at its actual clock, plus nine terms specific to that level. Those nine values are zero on the grid. Only the reactions can become entries. The separate one-second sample contributes no training rows.

## Fifteen shared inputs

Read Eastern session seconds from 18:00 on the preceding calendar day. Let P be the current ES mark and A the [typical minute range](m13-signal.md) available then. A new uninterrupted segment begins after an observation gap over ten seconds, a jump over 0.5%, a 180-second price freeze or a scheduled pause. Skip the first evening minute. A path spanning a reset is unavailable. Missing measurements enter as zero, with availability kept separately for auditing. Clip every predictor to [−4, 4]. No sample statistics from evaluation years set the scales.

| Input | Calculation |
|---|---|
| `f_sin`, `f_cos`, `f_sin2`, `f_cos2` | Sine and cosine at 2π times session seconds divided by 86,400 and at twice that angle. |
| `f_short_day` | Fraction of the two-hour horizon lost if the position must close 30 seconds before the scheduled segment ends. |
| `f_prior_return`, `f_location` | Use the previous full scheduled session's sampled cash prices O, H, L and C. With W = max(8 points, H − L), compute 2(C − O)/W and (2P − H − L)/W. |
| `f_gap` | Four times the change from C to the 18:01 ES mark, divided by W. This includes post-cash trading and the scheduled closure. |
| `f_night`, `f_open_night` | Change from the 18:01 mark in units of 50 basis points, or 200 × (end/start − 1). Update until 09:30 and freeze at the last mark strictly before 09:30. The second term repeats this value only from 09:30 up to 10:30. |
| `f_cash` | Same units from the first 09:30 mark. Zero before cash opens. Freeze at the last mark strictly before 16:00. |
| `f_twap` | P minus the time-weighted mean since the current segment began, divided by A times the square root of elapsed minutes. Each observed price contributes until the next observation. |
| `f_hour` | Change from the last mark at or before the one-hour lag, divided by A√60. |
| `f_breadth` | Translate the average one-hour fractional NQ and RTY change into ES points using the starting ES price. Subtract the ES change, then multiply by 2/(A√60). |
| `f_volatility` | Base-two log of A bounded to [−2, 2]. |

Use the first mark within ten seconds of the 18:01 or 09:30 start and require a final mark within ten seconds before a completed window ends. The 18:01 anchor and the final mark of each observed window must have changed within 30 seconds. The previous cash range covers 09:30 to just before 16:00 on the previous scheduled date, at most four calendar days old. Discard an interrupted range, a missing tape or a rollover date without searching farther back. NQ and RTY each require [fresh endpoints and uninterrupted history](m13-grid.md). These asynchronous snapshots cannot establish which market moved first.

## Nine reaction inputs

Let d be +1 for an original attack on a high and −1 at a low. Let r equal the direction of the observed confirmation. It is d on a break or a retest that holds, and −d on a rejection, failed sweep or failed retest. These signed terms let a linear estimate respond differently to buying and selling at an otherwise similar boundary.

| Input | Calculation |
|---|---|
| `f_attack`, `f_rule` | d and r. |
| `f_outside` | r if the original level is strictly above H or below L. Otherwise zero. |
| `f_acceptance` | r times √(10q), where q is the fraction of sampled ES marks inside the frozen pivot band, edges included, in the last two uninterrupted hours available strictly before this visit. A retest uses the later visit. |
| `f_retest`, `f_sweep` | r on any retest and r on a failed sweep respectively. Otherwise zero. |
| `f_volume` | r times the log base two of the most recent completed minute's volume relative to its preceding baseline. |
| `f_efficiency` | 3r times the absolute net move divided by total absolute movement from visit to confirmation. A same-mark confirmation contributes zero. |
| `f_body` | Three times the volume-weighted average signed candle body as a fraction of range over five completed minutes. Multiply V13's attack-oriented pressure by d to restore the upward-positive sign. |

The [volume checks](m12-context.md) wait two seconds after each minute ends and require five matched bars plus ten valid observations in the preceding 15-minute baseline. Candle pressure describes the observed price path. The archive supplies no ES aggressor flags. The level occupancy measure q counts observations, so sampling frequency and data gaps affect its interpretation. Neither quantity measures resting liquidity.

## Coverage before account checks

Each percentage uses every decision in its row, except cash drift, which uses only decisions at or after 09:30. Coverage means a measurement was available, even when its value was exactly zero. Main evaluation ends December 11, 2026.

| Sample | Decisions | Prior cash | Gap | Night drift | Cash drift | Hour move | Breadth | Volume |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2020 training | 5,634 | 89.9% | 87.2% | 88.6% | 97.3% | 99.2% | 83.7% | 96.8% |
| 2021 | 5,843 | 94.4% | 93.5% | 74.2% | 99.2% | 99.8% | 86.2% | 98.6% |
| 2022 | 7,926 | 97.0% | 96.3% | 92.3% | 99.4% | 99.9% | 85.1% | 95.2% |
| 2023 | 5,777 | 95.6% | 94.5% | 59.1% | 98.6% | 99.9% | 88.4% | 98.1% |
| 2024 | 6,175 | 94.7% | 92.2% | 65.4% | 99.0% | 99.8% | 86.2% | 97.8% |
| 2025 | 7,389 | 95.2% | 92.2% | 84.6% | 99.3% | 99.8% | 82.6% | 94.6% |
| 2026 | 7,508 | 94.6% | 91.1% | 89.4% | 99.1% | 99.7% | 86.6% | 58.2% |
| **2021–26** | **40,618** | **95.3%** | **93.3%** | **78.9%** | **99.1%** | **99.8%** | **85.7%** | **89.6%** |
| One-second overlap | 109 | 100.0% | 82.6% | 2.8% | 0.0% | 97.2% | 89.9% | 100.0% |

Cash drift was available on 15,471 of 15,612 eligible main decisions after the open. Only 2,978 of 4,105 first-hour decisions had usable overnight drift. The one-second check uses the prior session's main-feed cash range and the [last available peer quotes](../quant/m3_replay.py), but computes its own current ES paths. None of its 106 post-open decisions had an uninterrupted cash path. Minute volume coverage falls because the [bar archive](m3-volume.md) ends July 31, 2026.

## Reproduction and timing checks

The [builder](../tools/m14_features.py) reads the [V13 private events](m13-run.md), [ES tapes](m2-tape.md) and minute checks. Run from the project root with the research and archive dependencies.

```sh
python -m tools.m14_features --workers 3
python -m tools.m14_feature_check
python -m unittest tests.test_m14_features
```

The private tables contain 46,252 main reactions, 53,861 training-grid rows through December 2025 and 109 separate one-second reactions. The first 51,446 grid clocks, marks, ranges, stop distances and ordinary net outcomes matched the earlier V13 grid exactly. The last quarter of 2025 added 2,415 rows.

The [prefix replay](../tools/m14_feature_check.py) cut raw ES and peer observations at each decision and limited event context bars to those whose two-second delay had elapsed. It rebuilt each event at that clock, including its swing detector, and checked all 24 [predictors](../quant/m14_features.py) and the availability fields. The first and last represented dates per year gave 395 main checks across 14 dates and 452 grid checks across 12 dates. The separate one-second sample gave 109 checks across 18 dates. All matched exactly. A further comparison found identical shared inputs for 137 event rows at 136 distinct matching grid clocks. These checks cannot verify original publication times or resolve what happened between quotes.
