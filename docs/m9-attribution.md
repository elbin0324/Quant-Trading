# Model 9 · What happened after the exit?

**The main account gives very little recent evidence.** It took 306 trades in 2021–23, six in 2024 and one from January 2025 through December 11, 2026. It kept the symmetric [base exit](m9-exits.md) on every fill. The first-signal comparison below provides more observations on a different set of entries. These are historical simulations of one MES using ES marks.

## The main account

During development the model lost **$874.57** after costs. Of 158 losses, 134 reached a mark that would have covered the $3.72 round trip before an exit order. Three ticks earn only $3.75 gross. Just 53 reached half the forecast average gross win for that signal, and 35 reached half their planned target. Ten of the losses had nonnegative gross returns.

### Stops

The 94 stops lost $6,482.18 after costs. On the first observed breach, prices were already $108.75 worse in aggregate than the planned stops. During the wait for the market exits, prices improved by $26.25 in aggregate. That left **$82.50 of extra loss**, included in the result. Thirty-seven fills were worse than their own stops. Under combined stress the first breach cost $116.25 and the wait cost a further $21.25.

For each stopped trade, follow the original side to the scheduled time exit, ignoring both barriers. One path was interrupted before the deadline. On the 93 uninterrupted paths, 19 got back to the entry price and all 19 reached a mark covering fees. Only 16 did so before an adverse move of 1.5 times the initial stop distance. **Eleven would have finished profitable and 82 would have finished at a loss.** Waiting added $203.75 on the same entries, with $2,050 gained on 46 and $1,846.25 lost on 43. Four were unchanged. Waiting also exposed 42 to 1.5 times the planned loss distance and 19 to twice that distance.

One example shows how a recovery can mislead. On January 25, 2021 the model bought a failed rejection at 3,847.25 at 09:39:15 Eastern. The stop triggered at 3,840.50 at 09:48:47 and filled three seconds later at 3,841.00, losing $34.97 net. Price recovered enough to cover costs at one point. By the 11:09:16 time fill it had fallen to 3,794.50. Waiting would have lost **$267.47**. This was the largest adverse change from waiting among the 93.

### Profit targets

Remove just the profit target, preserving each entry, stop and clock. On the 96 development target exits, 46 improved by $2,523.75 in total, 45 worsened by $2,511.25 and five were unchanged. **The gain was $12.50. Twenty winners became losses.** Twelve positions eventually reached the stop. Under combined stress, the change was +$48.75 and 19 winners became losses. Any rerouting of later trades would change the question.

| 2021–23 setup | Fills | Losses | Stops with continuous data / all stops | Profitable at time exit | Target exits | Winners lost without target | Change without target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rejection including sweep | 124 | 68 | 36 / 36 | 3 | 32 | 5 | −$70.00 |
| Failed rejection | 21 | 11 | 7 / 7 | 0 | 5 | 0 | +$563.75 |
| Break | 143 | 71 | 45 / 46 | 8 | 56 | 13 | −$173.75 |
| Failed breakout | 14 | 6 | 4 / 4 | 0 | 3 | 2 | −$307.50 |
| Retest | 4 | 2 | 1 / 1 | 0 | 0 | 0 | $0.00 |

In 2024, all three stops would still have lost money at the deadline. Removing the single profit target added $30. The **only recent trade** bought a session-high break on December 18, 2025 at 08:40:56 Eastern at 6,831.50. ES reached 6,850.00 at 09:31:44, through the target of 6,849.50. The delayed fill at 6,849.25 earned $85.03 net. The same stop without the target would have exited at 10:10:58 at 6,834.75 for $12.53. A single $72.50 difference cannot establish the value of that target.

## More observations from the first-signal control

This [control](m9-plan.md) takes the first feasible setup in each window with the same symmetric exit and skips the forecast screen. The table uses its own entries. Waiting after a stop removes both barriers. Removing a target preserves the stop. These two changes describe separate groups of trades.

| Ordinary execution | Fills | Account net | Uninterrupted stops | Profitable at deadline | Reached 1.5× adverse | Change waiting on stops | Target exits | Change without target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 1,963 | −$9,576.11 | 681 | 89 | 403 | −$3,171.25 | 652 | −$942.50 |
| 2024 | 666 | −$2,780.02 | 210 | 34 | 120 | −$75.00 | 213 | +$1,765.00 |
| 2025–26 | 1,280 | −$6,364.10 | 475 | 87 | 301 | +$1,493.75 | 476 | +$416.25 |

Of 668 recent losses, 556 showed enough open profit to cover costs and only 192 reached half their target. Three of 478 stop paths lacked uninterrupted follow-up. Among the remaining 475, 163 revisited entry, 152 reached a profitable mark, 97 did so before reaching 1.5 times initial loss distance and 388 would have finished negative. The largest loss at the scheduled exit was $536.22.

Removing the target improved 219 recent outcomes, worsened 251 and left six unchanged. **116 winners became losses.** The +$416.25 change turned into −$343.75 under combined stress on that account's own fills. For comparison, [Model 8's 754 original recent entries](m9-bridge.md) gained $2,896.25 from the same change, with 47 winners lost. The entry sets, directions and frequencies differ.

**Largest recent stop overrun in this control.** On February 20, 2026 a short entered at 6,869.00 at 09:37:50 Eastern with a 6,889.00 stop. The first observed breach at 10:01:14 was 6,901.00. The fill at 10:01:17 was 6,913.00. Each step cost another 12 points, or $60. The planned $103.72 loss became **$223.72**. These adverse examples were selected after replay.

## How to interpret the numbers

The [audit](../tools/m9_attribution.py) replays each recorded order at its original latency, verifies the ledger fields and reconciles counts and net dollars against the account summaries. It measures open gains through the actual fill and also separately before the first order. Recovery marks must occur strictly after the stop fill and by the deadline. The time exit uses the first mark at or after the deadline, which can be later. Adverse distance uses the full path through that time fill. The [results](../artifacts/model9/attribution.json) also count first crossings strictly after stopping. On target removals the original stop stays live, including during the former target's pending delay. Interrupted trades follow the original gap rules. Unresolved alternatives are counted separately.

These comparisons freeze later entries even if positions would overlap or violate the budget. They cannot identify which trades would recover in real time. A sampled ES price cannot guarantee a corresponding MES fill. Combined stress doubles the entry and barrier delays and raises costs from $3.72 to $6.22.

Use the research dependencies, released offers, ledger and summary, and the same private `data/m2` ES files. Run `python -m unittest tests.test_m9_attribution` and `python -m tools.m9_attribution`. The output groups the main account under `periods` and the first-signal comparison under `first`. Both include ordinary and combined stress results split by setup.
