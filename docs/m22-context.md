# V22 · Which way was the market moving?

The [V21 detector](m21-events.md) describes a swing mostly relative to the direction of approach. A rise toward resistance and its mirror image, a decline toward support, can therefore look alike. [V22](m22-plan.md) tests whether the market direction and the surrounding session help price a long or a short. This changes both the information and the way the forecasts are expressed. A difference in results cannot isolate a specific variable.

[Context code](../quant/m22_context.py) · [Decision inputs](../artifacts/model22/context.csv.gz) · [Tests](../tests/test_m22_context.py)

## What was observable?

Every row shares its date and second with one V21 visit. All 26 added features are bounded to [−4, 4]. Positive price changes mean a rising ES market regardless of approach. An unavailable measurement enters as zero with a separate availability indicator for its group. A is the V21 trailing ES minute range observable at contact. The minimum price unit is a quarter point.

| Fields | Calculation and availability |
|---|---|
| Two signs | `a_d` is +1 for an approach from below and −1 from above. `a_level_d` is the original direction of the level. A return from the opposite side changes the first sign. |
| Six fields each for 30 and 90 minutes | Require uninterrupted history through the last observation at or before the start of the window. Record this availability, drift and range divided by A√minutes, signed efficiency, position within the range and relative volatility. |
| Three volume fields | Require thirty consecutive matched [ES minute bars](m16-context.md) in the current segment, with each minute released two seconds after its end. Record availability, distance from the volume-weighted average of (high + low + close)/3 divided by A, and the volume-weighted average of (close − open) divided by the bar range floored at one tick. This estimates the location of traded activity from bars. It cannot identify order flow or the true trade-weighted mean price. |
| Four pre-open fields | Use observed ES marks from 08:30 inclusive to 09:30 exclusive Eastern. Release at 09:30:02 only if the first and last observations are within ten seconds of the endpoints and the visit still belongs to that uninterrupted segment. Record availability, current price minus the high, current price minus the low, and last minus first price. Divide each difference by A√60. The range can remain available after 16:00. |
| Five cash-session fields | Record whether the visit falls in 09:30–16:00 Eastern, excluding 16:00, and the fraction of those 390 minutes elapsed. The remaining fields require a first ES observation within ten seconds of 09:30 and continuity through the current cash-session visit. Record opening-reference availability, drift since that observation divided by A√elapsed minutes with at least one minute in the denominator, and position within the range since that observation. Outside the cash session all five values are zero. |

For each rolling window, sample the last observation at or before each minute offset back from the visit, including the current price. Efficiency is signed net movement divided by the sum of absolute changes between those samples. Relative volatility is log₂ of the root mean square of the latest five changes divided by that of the full window. Floor both root mean squares and the efficiency denominator at one tick. Highs and lows include every observed mark from the first sample through contact. Range position is twice the distance above the midpoint divided by the range floored at one tick.

The current visit never receives a later daily high, a prior contract's closing mark, a post-contact response or a minute bar whose publication lag has yet to elapse. [Snapshot timestamps](m2-tape.md) use assumed Eastern wall time. The first recorded ES price around 09:30 is an opening reference. The source does not identify the official cash open or intra-snapshot extrema.

## Coverage and checks

| Sample | Visits | 30 min | 90 min | Matched volume | Pre-open available / released | Cash anchor / cash visits |
|---|---:|---:|---:|---:|---:|---:|
| 2020 seed | 13,597 | 13,596 | 13,385 | 12,503 | 4,774 / 4,903 | 4,796 / 4,905 |
| 2021 through December 11, 2026 | 102,015 | 102,015 | 101,125 | 86,458 | 38,678 / 39,331 | 37,817 / 38,124 |
| 2025 onward | 36,646 | 36,646 | 36,234 | 25,768 | 12,587 / 12,696 | 12,086 / 12,153 |

The separate minute archive ends in July 2026. No later visit has these volume terms available. Availability can identify data regimes, so a model can change predictions when a source disappears.

All 115,612 date and second keys, approach signs and original signs matched V21. A private replay truncated ES and the published bars at 42 cutoffs across 27 sessions and blanked the unused activity and peer inputs. All 1,792 compared rows, including overlapping prefixes, matched exactly. Synthetic tests reflect the price path, interrupt each reference window and check both sides of the two-second release boundary.

Run `python -m unittest tests.test_m22_context` to repeat the synthetic checks. Rebuilding the [context file](../artifacts/model22/context.csv.gz) with `python -m tools.m22_study --stage context` requires the private sources and V21 event and coverage files. The runner verifies the original source fingerprints before extraction.
