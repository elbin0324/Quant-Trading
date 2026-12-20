# V14 · Could exits have saved the model?

**Every tested exit lost money.** The 1,876 ordinary trades with known exits lost $8,356.22. Closing after ten minutes recovered $2,300 on those entries, but the uncertainty interval includes a loss from the change. A second account could exit on a new opposite forecast. It never received one while a position was open.

One trade on January 19, 2024 has no exit price in either scenario. Before this interruption 973 ordinary trades had lost $3,220.81 and 965 stressed trades had lost $5,879.80. The full-period totals below include later settlements with the balance carried forward using known outcomes only. Those later decisions are provisional. A separate [minute-price sensitivity](#what-if-the-other-archive-had-been-available) tests the consequences of valuing this missing exit.

## Exits on the same entries

The [model](m14-learn.md) learns from a pair of long and short payoffs under the [same protection](m13-exits.md) as the primary account. Each decision fixes a stop of eight current typical minute ranges, bounded to 8–20 points and rounded up to a quarter point. The actual stop price depends on the delayed entry. The deadline is two hours from the decision or 30 seconds before segment end, whichever comes first. A trade requires at least 30 minutes 45 seconds of remaining session time.

| Same positions and entry prices | Ordinary net | Change vs primary | 95% interval for change per scheduled day | Stressed net |
|---|---:|---:|---:|---:|
| Initial stop and deadline | −$8,356.22 | — | — | −$9,999.83 |
| Initial stop and ten-minute deadline | −$6,056.22 | +$2,300.00 | −$4.47 to +$7.97 | −$10,354.83 |
| Take profit one stop distance above entry for longs or below for shorts | −$9,726.22 | −$1,370.00 | −$3.87 to +$1.92 | −$12,311.08 |
| Trail one stop distance behind the best price after gaining that much | −$9,023.72 | −$667.50 | −$2.77 to +$1.80 | −$11,628.58 |
| Two-hour deadline without a stop | −$9,699.97 | −$1,343.75 | −$5.61 to +$3.56 | −$13,248.58 |

The [matched comparisons](../artifacts/model14/exits.json) keep only pairs whose two prices are known. The ten-minute rule alone had a price for the January interruption. That extra observation is excluded from the table. Each stressed alternative uses the 1,839 completed stressed entries. The comparisons ignore changes to later availability. Without a stop, 308 ordinary positions would still have been open at the next accepted signal. Intervals use 5,000 paired whole-month resamples over all 1,482 scheduled dates, seed 4017. They hold the fitted model fixed.

## Why did the adaptive account never exit early?

The [secondary account](../artifacts/model14/adaptive-ledger.csv.gz) takes the same entry decisions when free and able to fund them. After a fill, watch for a new approved forecast in the opposite direction. At simultaneous decisions use the strongest absolute advantage in stop units, then earliest contact, approach sign and stage. A forecast at the exact entry second cannot close the trade.

An opposite forecast sends an exit with six seconds of delay, twelve under stress. Only an earlier deadline can replace the existing one. Stops remain active throughout the wait. A stop ready by the new deadline takes priority, including ties. Gaps and missing prices retain the original rules. An exit consumes the signal, without an automatic reversal. A fresh decision at or after the exit can open another trade. Both accounts independently rerun the full cash and occupancy checks.

Only 122 of 4,849 approvals were short. Just 20 sessions had both long and short approvals. During 1,178 occupied ordinary positions there were 2,544 later approvals at 2,539 distinct decision times. **Every one agreed with the open position.** Stress had 2,486 such approvals and none opposed the position. The [file of changed settlements](../artifacts/model14/adaptive.csv.gz) consequently has a header only. The [execution tests](../tests/test_m14_execution.py) use synthetic reversals to exercise earlier exits, pending stops, competing proposals, interruptions and later entries.

## Risk when prices stop updating

Ordinary stops accounted for 750 exits and −$72,217.50. The 1,117 scheduled exits gained $63,778.51 and nine gap exits gained $82.77. Removing protection would have turned 133 stopped trades into winners, but worsened net results overall.

| Observed settled losses | Ordinary | Stress |
|---|---:|---:|
| Trades losing more than their own planned loss | 452 | 387 |
| Total loss beyond those plans | $3,168.75 | $2,612.50 |
| Trades losing more than $120 | 16 | 20 |
| Dates ending below −$300 | 4 | 2 |
| Gap exits after the scheduled deadline | 2 | 1 |

On November 20, 2026 the ordinary account bought at 7,142.75, with $103.72 at risk including costs. The last price change before the freeze was to 7,141.75 at 07:21:12 Eastern. The next changed mark was 7,030.50 at 12:50:27. The gap rule used that return price, 3 hours 45 minutes 23 seconds beyond the scheduled deadline. The resulting **$564.97 loss** was $461.25 beyond plan. A frozen feed cannot show how or when an actual stop would have filled. This simulation uses sampled ES prices as proxies for one MES.

## What if the other archive had been available?

The [separate calculation](../artifacts/model14/resolution.json) investigates the unresolved order after the main study. Ten submissions across five policies and two execution scenarios in the main ledger lacked prices. They came from two decisions during the same interruption. We kept the original study unchanged and reran the primary accounts under a hypothetical liquidation.

On January 19, 2024 the ordinary long entered at 4,866.00 with a stop at 4,854.75. The stressed long entered at 4,865.75 with a stop at 4,854.50. The sampled feed last changed at 15:09:02 Eastern. It reached the 180-second stale threshold at 15:12:02 and never showed another usable price in the session.

The first minute boundary after the stale alert plus either exit delay was 15:13. The [separate ES archive](m3-volume.md) contained all 44 bars from the entry minute through that close. Their minimum was 4,859.75, above both stops. Of 785 ordinary marks through the last price change, 783 fell within their corresponding minute ranges. Two were outside by at most half a point. The archives have imperfect alignment and cannot establish an actual MES fill.

| Value assigned to the missing exit | Ordinary trade | Ordinary account net | Stressed trade | Stressed account net |
|---|---:|---:|---:|---:|
| Final minute low, 4,867.75 | +$5.03 | −$8,351.19 | +$3.78 | −$9,996.05 |
| Minute close, 4,870.00 | +$16.28 | −$8,339.94 | +$15.03 | −$9,988.55 |
| Final minute high, 4,870.25 | +$17.53 | −$8,338.69 | +$16.28 | −$9,987.30 |

Each replay preserves the halt for the rest of the session and recomputes subsequent order eligibility from cash. Using the minute close leaves all ordinary submissions intact. Under stress it displaces one later order with another that loses $3.75 more. The resulting gain is $11.28. The high and low are sensitivity checks. They may have occurred before the alert or order delay. This analysis cannot establish bar publication latency or intraminute price order.

## Separating charges, delays and changed trades

On the same ordinary decisions, doubling the entry and stop delays from 6/3 to 12/6 seconds cost $277.50 at entry and added $1,623.75 at exit. Increasing the round trip from $3.72 to $6.22 cost another $4,690. Those changes alone would give −$11,699.97 on the 1,876 pairs. Replaying the stressed orders under their own funding and occupancy constraints improved that result by $1,700.14 to −$9,999.83.

Against [V13](m13-results.md), ordinary V14 shared only 142 completed entry decisions and switched sides on 68. Those changes added $1,950. Omitting 2,528 former trades added $3,539.16, while the 1,734 new trades lost $8,731.73. The net difference was **−$3,242.57**, or −$2.19 per scheduled day with a 95% interval of −$10.89 to +$6.87. The stressed difference was −$7.62 overall, with both accounts exhausting available risk above the reserve.

## Reproduce

From the project root with the research dependencies installed, run the following commands.

```sh
python -m unittest tests.test_m14_execution
python -m tools.m14_exits
python -m tools.m14_resolution
```

The [exit replay](../tools/m14_exits.py) checks each possible shortened exit using the opposing opportunity's delayed entry timestamp and price. The [resolution replay](../tools/m14_resolution.py) uses the published bar summaries under `evidence` in `resolution.json`. Both commands rewrite their own diagnostic outputs. Append `--rebuild` to each to recompute those inputs from the private `data/m2` tapes and, for the missing exit, `data/m3bars`. The private [adaptive path calculation](../quant/m14_execution.py) reads no previously published outcome columns.

As a separate check, the [observation-by-observation replay](../tools/m13_path_check.py) matched the entry, exit, trigger, reason, cash and intratrade bounds on all 4,849 approved sides under both execution assumptions. Before accounting for occupancy, three approved entries per scenario lacked an exit price. The first one blocked both subsequent entries.
