# V17 · Do six more seconds explain the losses?

**On the same 463 breadth proposals, the slower replay improved gross by $831.25 and increased costs by $1,157.50.** Both replays lost money. Entry prices helped in the slower replay, but the change in total gross is uncertain.

[Protocol](m17-plan.md) · [Clocks](m17-clock.md) · [Paths](../artifacts/model17/paths.csv.gz) · [Controls](../artifacts/model17/paths.json) · [Delay comparison](../artifacts/model17/paths-delay.json) · [Accounts](../artifacts/model17/accounts.json)

## How the order is priced

At a half-hour decision use the latest ES mark no more than six seconds old. Price one MES at $5 per ES point using the first sampled ES mark at least six seconds after the decision, or twelve under stress. Each side has its own protective stop. Set its distance from the fill to the preceding 15-minute range clipped to 4–20 points. A move before entry cannot trigger a stop. A later observed adverse touch starts another full delay. Even if price recovers, the order stays committed.

Exit on the first mark at or after the earlier of the delayed stop and 1,790 seconds from the decision. A tie goes to the clock. A ten-second buffer allows the next decision to proceed after an uninterrupted exit. We require a full 30 minutes of scheduled runway and omit the 16:00 slot before June 28, 2021.

A gap over ten seconds, a move over 0.5% between prints or 180 seconds of stale price can interrupt the order. Before entry that cancels it. After entry use the first usable return in the same trading segment, or retain an unresolved exit if none exists. Record observed highs and lows from fill through liquidation. Gross uses the assigned exit mark, even if it is well beyond the stop price. These are transaction proxies without a MES bid, ask or queue.

## What does a simple directional rule earn?

The first control goes long at every eligible clock. The second follows the sign of the previous 15-minute ES change, passing on zero. This mechanical comparison has no learned gate or account limits. The unit is dollars per eligible clock with both outcomes known. Passes and cancellations contribute zero.

| Evaluation since 2021 | Paired clocks | Long gross | Momentum gross | Long net | Momentum net | Momentum minus long net, 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| All, ordinary | 53,211 | +0.11 | −0.13 | −3.60 | −3.70 | −0.10 [−0.50, +0.32] |
| All, stress | 53,211 | +0.12 | −0.06 | −6.10 | −6.02 | +0.07 [−0.32, +0.47] |
| Cash, ordinary | 14,565 | +0.38 | +0.11 | −3.34 | −3.52 | −0.18 [−1.24, +0.90] |
| Cash, stress | 14,565 | +0.32 | +0.19 | −5.90 | −5.89 | +0.01 [−1.03, +1.10] |

Two of 53,213 clocks had unresolved exits, one in the cash subset of 14,566. Of the others, 11 canceled in the ordinary replay and 14 under stress. Momentum passed on 2,144, including 341 in cash hours. The ordinary long control had 359 gap exits, and 5,813 losses exceeded the intended stop distance before fees.

## What changed on the approved orders?

This descriptive follow-up holds each V17 approval and side fixed before funding. The cash list uses breadth, including its ES fallback. The combined list adds four other-hours approvals. One canceled under both delays. Every other selected path had a price in both replays. Costs were $3.72 ordinary and $6.22 stressed per completed round trip.

| Dollar totals | Breadth | Combined | Breadth since 2025 |
|---|---:|---:|---:|
| Proposals | 463 | 467 | 42 |
| Ordinary gross | +1,082.50 | +1,070.00 | −475.00 |
| Entry contribution | +491.25 | +510.00 | +201.25 |
| Exit contribution | +340.00 | +323.75 | +180.00 |
| Stressed gross | +1,913.75 | +1,903.75 | −93.75 |
| Extra cost | 1,157.50 | 1,165.00 | 105.00 |
| Ordinary net | −639.86 | −663.52 | −631.24 |
| Stressed net | −966.11 | −994.77 | −354.99 |

For a long the entry contribution is $5 times ordinary entry minus stressed entry. The exit contribution is $5 times stressed exit minus ordinary exit. Reverse the signs for shorts. The second term combines changes in the absolute stop, trigger and exit timing. Of 463 breadth orders, 107 exited at a different second and 14 changed exit reason. Ordinary exits included 357 time limits, 104 stops and two gaps. For 62 positions, gross losses exceeded the planned stop distance by $592.50 in total. Stress had 52 such positions costing $627.50 beyond the plan.

The average gross change per breadth approval was +$1.80 [−$0.05, +$3.96]. After additional costs the change was −$0.70 [−$2.55, +$1.46]. On the 42 recent approvals the net change was +$6.58 [−$5.71, +$23.24]. Each interval resamples 5,000 whole calendar months with seed 4017, keeping paired outcomes together and recomputing the pooled denominator. The estimates provide no reliable choice of execution delay. The funded accounts also enforce risk and interruption limits, so their results differ from the fixed lists.

## Reproduce

Run `python -m tools.m17_paths` for controls and `python -m tools.m17_paths --sensitivity` for the approved orders. Both verify the published [settlements](../quant/m17_paths.py). To reprice from private ES tapes use `python -m tools.m17_paths --rebuild --workers 2` first. The synthetic tests run with `python -m unittest tests.test_m17_paths`.
