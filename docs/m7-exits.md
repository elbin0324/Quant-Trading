# Model 7 · One exit path for both directions

The [replay](../quant/m7_exit.py) starts its entry clock when a reaction qualifies. The earlier level contact supplies the volatility estimate. A hypothetical long and short share every fill and holding time, so their gross dollars have opposite signs. The [account rules](m7-plan.md) allow only one of these trades at a time.

## How price can reverse after a barrier touch

These [synthetic observations](../tests/test_m7_exit.py) use a one-point volatility estimate at contact. Each barrier is six points from the actual entry.

| Seconds from reaction | ES mark | Ordinary timing | Doubled delays |
| ---: | ---: | --- | --- |
| −6 | 4,999.00 | Contact | Contact |
| 0 | 5,000.00 | Submit entry | Submit entry |
| 5 | 5,008.00 | Pending | Pending |
| 8 | 5,001.00 | Enter | Pending |
| 10 | 5,006.75 | Inside the barriers | Pending |
| 12 | 5,007.00 | Upper barrier triggers | Enter |
| 13 | 4,994.75 | Exit pending | Lower barrier triggers |
| 15 | 5,009.00 | Exit | Exit pending |
| 18 | 5,000.00 | Flat | Exit pending |
| 21 | 5,009.00 | Flat | Exit |

With ordinary timing, a move through the opposite barrier at second 13 leaves the first order in force. The long earns eight points, or $40 gross on one MES. The short loses $40 gross. After the $3.72 round trip these alternatives net $36.28 and −$43.72 respectively.

With doubled delays the lower barrier triggers an exit due at second 19. The next observation arrives at second 21. By then the long earns $10 gross despite the downward trigger. **The barrier identifies the order. The fill determines the payoff.**

## From decision to fill

1. Multiply the positive contact volatility estimate by six, bound the result to 6–20 points, and round up to a 0.25-point tick. Keep exact ticks unchanged. This distance is fixed before entry.
2. Use the [historical session clock](m5-exits.md). Session seconds run from 18:00 Eastern on the preceding day through the last second before 17:00. Before the June 28, 2021 trade date, the 16:15–16:30 pause separates two segments. A reaction needs at least 1,845 seconds left in its segment. The old afternoon reopening has only 1,800 seconds.
3. Enter at the first observation at least six seconds after the reaction, or twelve under stress. Set both barriers at the fixed distance above and below that fill. The time exit is due 90 minutes after entry or 30 seconds before segment end, whichever comes first.
4. The first touch or breach strictly before that deadline submits a market exit. Record its time in `barrier_s`. Fill at the first mark at least three seconds later, or six under stress. If the scheduled time exit is due sooner, use the first mark at or after its deadline and retain the earlier barrier time. An exact tie goes to the barrier order. Neither barrier trails. The realized gain or loss can exceed the planned distance.

## Missing observations and accounting

An interval over ten seconds, an absolute move over 0.5% of the previous mark or 180 seconds without a price change interrupts execution. Count unchanged time before the reaction back to the last interruption or segment start. For a stale price, wait for a changed observation. The returning mark takes priority over a pending entry, barrier or time exit. Only marks inside the original segment can supply a fill.

| Reason | What happened | Gross for one long MES |
| --- | --- | --- |
| `upper`, `lower`, `time` | The first eligible exit order filled. | (exit − entry) × $5 |
| `gap` | An open trade exited at the first usable return, even after its deadline. | (exit − entry) × $5 |
| `cancel` | The path broke or ended before entry. Release at the return or segment end. | $0 |
| `unresolved` | An open trade lacked a usable exit before segment end. | Missing |

The output stores `entry_s` and `exit_s` as session seconds and `entry` and `exit` as prices. For an unresolved position, `exit_s` records segment end and the exit price stays missing. Reverse the sign of realized gross for a short. Deduct the chosen round-trip cost once per completed trade. Sampled ES marks can miss intervening extremes and cannot establish executable MES prices or actual order latency.

Run `python -m unittest tests.test_m7_exit` with the research dependencies. The tests compare every output field against an independent streaming loop on 160 synthetic paths at both delays. Separate cases check mirrored prices, irregular observation times, exact ties, stale returns and both session schedules.
