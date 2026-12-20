# V20 · How reliable were the historical outcome clocks?

The [audit](../tools/m20_context.py) compares frozen V16 and V17 ordinary paths with another ES observation clock. Even an estimate trained only on earlier years can learn a payoff that depends heavily on sampling.

## Chronology

All 48 saved V17 regression equations satisfy the ridge normal equations on earlier years' paired outcomes within an absolute residual tolerance of 0.0000001. This covers six forecast years, four designs and two responses. The check recomputes training support, centering and the equations with the original coefficients. It does not train a model.

Of 16,524 cash clocks including the seed year, 14,383 used the ETF context. The shortest endpoint lag was 60 seconds and the oldest reported component at either endpoint was 59 seconds old. At all 1,949 evaluation clocks lacking ETF coverage, the breadth model used exactly the ES prediction and side. These checks support the published timestamp conventions. They cannot prove real-time delivery or rule out selection across earlier experiments.

## Earlier touches

For each side, inspect only complete ES minutes **starting strictly after the delayed entry and ending strictly before the earlier of the sampled trigger and the deadline**. V16 wide uses the original level, half the excursion rounded up to a tick for the stop, one excursion for the target and a deadline 1,800 seconds after contact. V17 uses its published stop from the entry fill, no target and a deadline 1,790 seconds after the clock. The alternate archive runs through July 31, 2026. Exclude interrupted sides, missing minutes and paths with no qualifying interior.

| Ordinary funded policy | Sent | Checked | Earlier touch | At least one tick beyond | Median lead from first bar end |
|---|---:|---:|---:|---:|---:|
| V16 v15_wide | 510 | 384 | 86 | 56 | 63 s |
| V16 wide_full | 297 | 226 | 57 | 34 | 99 s |
| V17 breadth | 456 | 441 | 26 | 17 | 16 s |

The first conflicting minute can touch the stop, target or both. If both are hit, the bar cannot order them. The penetration count uses the whole eligible window. The median is conditional on a conflict. The check favors longer paths with whole minutes available. Different horizons and barrier rules prevent ranking policies by these counts.

On March 11, 2025 the V16 wide_full short at session second 57,755 filled at 57,761. Minute 969 ended at 58,200 and reached 5,614.50 against a 5,614.25 stop. The sampled target trigger was at 59,254. Across 11 wide_full cases with an earlier stop alone in the first conflicting minute and a different sampled settlement reason, the original account recorded +$324.08. That sum describes the original trades only. Feed timing and contract alignment remain uncertain. An ES bar cannot establish an executable MES quote or a revised return.

## Exposure of the 2026 training sets

Each pair has a priced ordinary outcome on both sides under its original rules. Check each uninterrupted side with complete interior minutes and retain the pair if at least one side qualifies. Count a conflict on either side only once per decision. All training dates precede 2026.

| Population | Original pairs | Checked pairs | Earlier touch | At least one tick beyond |
|---|---:|---:|---:|---:|
| V16 wide | 28,726 | 27,136 | 9,368 | 3,058 |
| V17 cash | 14,237 | 14,177 | 2,106 | 745 |
| V17 all hours | 51,626 | 50,969 | 6,039 | 2,087 |

Cash is a subset of all hours. These are disagreements between recorded clocks, with repeated and overlapping observations. Before another fit, compare barrier timing on prospectively logged, matched contracts with known quote continuity and actual information availability.

## Reproduction

Run `python -m tools.m20_context --check` with the research dependencies and published artifacts. This checks training chronology, record alignment, minute bounds and summaries against `artifacts/model20/context.csv.gz` and `context.json`. The compressed records identify version, session date, clock, incoming direction (zero on V17), trade side, first conflicting barrier and minute, and penetration flag. Minute −1 means no hit or a missing window, distinguished by the barrier field.

Only `python -m tools.m20_context` rebuilds those two outputs from the private `data/m3bars` files. The published derivative alone cannot verify the source extrema. Run `python -m unittest tests.test_m20_context` for invented boundary, gap, side, training and funded-order checks.
