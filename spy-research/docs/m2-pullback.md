# Does waiting for a pullback improve simulated entries?

The [pullback replay](../quant/m2_pullback.py) is an execution diagnostic on the [paired rank-only strategy](m2-pair.md). It keeps the earlier model, prior-year ranking threshold and predicted direction. It has no role in model selection. The archive has neither the MES bid and ask nor order queue information. A trade through a price on ES cannot establish that a resting MES order would have filled.

## Development results

Over the 498 scheduled sessions in 2022–23, waiting for a pullback lowered the aggregate loss by reducing turnover. **The average loss per completed trade increased** from USD 1.44 to USD 2.21.

| Simulated entry | Completed | Cancelled | Active days | Median trades per day | Gross USD | Cost USD | Net USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary delayed market | 767 | 0 | 309 | 2 | 1,750.00 | 2,853.24 | −1,103.24 |
| Pullback and reclaim, then delayed market | 354 | 814 | 217 | 0 | 533.75 | 1,316.88 | −783.13 |

The pullback strategy had 223 stop exits and 131 timed exits. Both replays resolved all open positions. The 95% interval for pullback mean daily net was USD −5.60 to +2.71 using calendar-month resampling. The development period motivated this comparison and cannot validate it independently.

## Entry sequence

1. At a ranked candidate, freeze the two-sided model's chosen direction, original signal mark and widened absolute stop. Measure one quarter of the mark-to-stop distance in points and round up to a whole tick. Subtract it from the mark for a long, add it for a short.
2. Allow six seconds before observing the pullback. Watch the next 120 seconds, including both endpoints. The permitted window is from signal second +6 through +126. The first qualifying mark must move against the chosen direction relative to the preceding observation and reach or pass the pullback price. A repeated price cannot start a test.
3. Require a later distinct favorable move at least one tick back through the pullback price within that same window. The simulated market request begins at this reclaim. Before the request, cancel if ES touches or crosses the stop, jumps more than 0.5% between observations or goes more than ten seconds without an observation. Expiry also counts as cancellation. No price or fill is invented.
4. After the request, use the [ordinary simulator](../quant/m2_sim.py). Entry takes the first qualifying observation at least six seconds later. A move through the stop during this delay can produce a losing entry and delayed stop exit. There is no opportunity to reject an unfavorable fill after seeing its price. Keep the 45-minute maximum hold from entry, the original absolute stop, three-second stop delay, no profit cap and USD 3.72 assumed round-trip cost.

For example, for a long at a 5,000.00 signal mark with a 4,997.00 stop, the pullback price is 4,999.25. An eligible fall to 4,999.00 followed by a rise to 4,999.50 starts the market request. The eventual fill is whatever the delayed price observation supports.

## Accounting and limitations

Skip signals with fewer than 162 seconds remaining in the segment. That reserves six seconds to activate, 120 to observe, six for market latency, ten for sampling gaps and 20 for the scheduled exit buffer. This check uses only the calendar.

Reapply the portfolio controls chronologically. The waiting period occupies the one available position slot. An expired or cancelled setup consumes one of five daily attempts, with no fill cost. Earlier exits or cancellations change which later opportunities are available, so these are two portfolio replays with different trade counts. The usual three-fill cap, ten-minute post-exit cooldown and daily loss limit remain in force.

The ledger's `s`, `mark`, `rank` and `expected` retain their original decision-time values. The forecast belongs to the ordinary paired model and has no calibration for this changed entry rule. The `entry_s` and `entry` fields record the actual simulated delayed reference for trades that entered.

Run `python -m unittest tests.test_m2_pullback` in the research environment. Tests cover mirrored directions, inactive clocks, delayed adverse fills, expiry, gaps, incomplete exits, segment boundaries and attempt limits.
