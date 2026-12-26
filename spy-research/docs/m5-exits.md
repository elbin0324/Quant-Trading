# Model 5 · Two directions from one confirmation

The [research replay](../quant/m5_exits.py) prices a hypothetical long and short from each eligible ES observation. For an upward reaction the long follows the move and the short fades it. For a downward reaction the short follows and the long fades. Both use the same delayed entry and the same predetermined stop distance. These are mutually exclusive alternatives. Adding their payoffs together would misstate what one account could trade.

## A worked example

Suppose ES confirms an upward reaction at 5,000.00. The typical one-minute range at contact is 1.50 points. The ten-minute rule therefore sets a three-point stop distance. These **synthetic observations** illustrate how the [execution test](../tests/test_m5_exits.py) handles slippage.

| Seconds after confirmation | ES mark | Ordinary replay |
| ---: | ---: | --- |
| 0 | 5,000.00 | Freeze the stop distance and hold time. |
| 3 | 5,000.50 | Entry pending. |
| 6 | 5,001.00 | Fill either side. Set the long stop at 4,998.00 and the short stop at 5,004.00. |
| 9 | 4,998.00 | Trigger the long stop. |
| 12 | 4,997.25 | Exit the long. |
| 15 | 5,000.25 | The short remains open. |
| 18 | 4,997.75 | The short remains open. |
| 21 | 5,004.25 | Trigger the short stop. |
| 24 | 5,004.75 | Exit the short. |

Either trade loses 3.75 points, or $18.75 gross on one simulated MES. The modeled $3.72 round trip brings the loss to $22.47 against a planned $18.72 including expenses. **A protective stop cannot cap a realized loss.**

With doubled latency the short enters at 4,997.25 at second 12. Its stop at 5,000.25 triggers at second 15. The move back below the stop at second 18 leaves the exit order pending. It fills at 5,004.25 at second 21, losing $35 gross. The delayed long remains unresolved on this short example.

## What can be decided before entry

Use the one-minute range estimate A frozen at contact by the [reaction detector](m4-touch.md). The [Model 5 detector](../quant/m5_events.py) applies the historical session clock below. Round the chosen distance **up** to the next 0.25 point, keeping exact ticks unchanged. Omit the horizon on both sides if the result exceeds 20 points.

| Time from fill | Distance in points | Minimum time left at decision |
| --- | --- | --- |
| 10 minutes | Larger of 3 and 2 × A | 645 seconds |
| 30 minutes | Larger of 5 and 3.5 × A | 1,845 seconds |

Freeze this distance before observing the entry. At the delayed fill, subtract it for a long stop or add it for a short stop. The absolute stop, fill, subsequent trigger and payoff are realized fields. Keep them out of predictors. There is no profit target or trailing adjustment. At the distance cap, planned loss is $100 gross on one MES.

Session seconds start at 18:00 Eastern on the preceding day. Use the full-session calendar supplied by the caller. Through June 25, 2021 the 16:15–16:30 Eastern pause separates the session into two segments. Starting with the June 28 trade date, [CME eliminated the pause](https://www.cmegroup.com/notices/electronic-trading/2021/06/20210621.html). The session ends at 17:00 Eastern. A decision needs the entire planned holding time plus 45 seconds before its segment ends. Under continuous sampling this covers up to 21 seconds until a stressed entry and up to nine more seconds to observe a timed exit.

## Execution and unavailable observations

1. Enter at the first observed mark at least six seconds after confirmation. Start the deadline at that fill plus the full holding time. For latency stress use 12 seconds to enter.
2. A touch or breach before the deadline triggers the protective stop once. Fill at the first mark at least three seconds later, or six seconds under latency stress. If the preset time exit is due earlier, use the first mark at or after the deadline and retain any earlier trigger for audit. An exact tie goes to the stop.
3. An interval over ten seconds, an absolute move over 0.5% of the previous mark, or 180 seconds without a price change interrupts execution. Include the unchanged interval before confirmation, up to the last interruption or segment boundary. Once stale, wait for a changed observation. An interruption cancels an unfilled entry at zero gross. For an open position it forces a gap exit at the returning mark, even after a stop trigger or deadline.
4. Never fill during a scheduled break or in a later segment. If the segment ends without an entry, record a cancellation. If it ends without an exit after entry, record an unresolved trade with no gross value. The segment end is an accounting timestamp in that case.

The replay returns gross dollars as market side × (exit − entry) × $5. Apply expenses once downstream on completed trades. The [fee assumptions](m4-data.md#what-the-data-can-verify-about-execution) give $3.72 for the ordinary round trip and $6.22 with an additional tick on each fill. Cross the cost and delay settings to separate their effects. Sampled ES prices can miss stop breaches between observations. They cannot establish executable MES bid and ask prices, order arrival, queue position or what happened during outages.

## Independent replay check

Run `python -m unittest tests.test_m5_exits` with the research dependencies. The tests compare the paired replay with a separate single-side loop over fresh observations. They cover mirrored paths, delayed fills, competing deadlines, preexisting stale prices, missing data and both session schedules.

With the raw private observations, generated panels and archive dependencies in place, run `python -m tools.m5_exit_check --workers 2`. The [audit](../tools/m5_exit_check.py) reopens each day’s ES timestamps and prices, checks signal alignment and distance, then compares the stored outcomes with the single-side replay. The event files contain eight fields for each side and delay. The training grid keeps one gross amount per side at the ordinary delay.

| Private panel | Decision and horizon pairs | Paths checked | Outcome fields checked | Mismatches |
| --- | ---: | ---: | ---: | ---: |
| Main events, 2020–26 | 188,756 | 755,024 | 6,040,192 | 0 |
| One-second events | 379 | 1,516 | 12,128 | 0 |
| Regular training grid | 406,261 | 812,522 | 812,522 | 0 |

Agreement checks the two implementations on the stored rows. Both use the same raw prices and timing assumptions. The [snapshot timing comparison](m5-book.md) illustrates why a recorded timestamp can still differ from the market time of a trade.
