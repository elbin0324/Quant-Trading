# Model 9 · Which exit should the trade use?

The [replay](../quant/m9_exit.py) compares eight ways to close a single simulated MES contract. Each comparison uses the same side and entry. Every exit closes the entire position. The [forecast and account](m9-plan.md) decide whether to take a trade and which rule to use before seeing the fill.

## Set the distances at the signal

All distances are in ES points. Round **up** to the next 0.25 point, keeping exact ticks unchanged. Use the average true range (ATR) recorded at the original level contact.

* **B** is the [Model 8 distance](m7-exits.md). Multiply ATR by six, constrain the result to 6–20 points and round up.
* **S** measures how far the price would need to travel back through the level. For a long, take the lower of the band floor and the lowest mark from contact through trigger. For a short, take the higher of the band ceiling and the highest mark. Use the actual trade side, even for a failed setup or a historical forecast that opposed the conventional side. This price is the `anchor`.
* To get **S**, take the distance from the trigger mark to the anchor and add the larger of 0.5 point and half an ATR. Allow at least four points and at least two ATRs, then cap at 20 points and round up. The `clipped` flag records whether the cap shortened this distance, even in the two controls that use B.

Place the stop and target at the specified distances **from the delayed entry**. The account can reserve risk before sending an order. A changed entry price or the 20-point ceiling can put the stop inside the observed extreme. The account still takes the order. Neither the position limit nor the stop guarantees a maximum loss.

## Isolate each change

| Rule | Initial stop | Profit or other early exit | Maximum from entry | Comparison |
| --- | --- | --- | ---: | --- |
| `base` | B | B | 90 min | Original symmetric control |
| `stop` | S | B | 90 min | Change the stop only |
| `uncap` | B | None | 90 min | Remove the original target |
| `runner` | S | None | 90 min | Remove the target from `stop` or change the stop in `uncap` |
| `scalp` | S | Half B rounded up | 90 min | Bring the target in from B |
| `trail` | S | Lock and trail after a gain of S | 90 min | Protect an open gain compared with `runner` |
| `stall` | S | One progress check at ten minutes | 90 min | Cut a weak trade compared with `runner` |
| `quick` | S | Half B rounded up | 10 min | Shorten the `scalp` clock |

The smaller target can still exceed S. The two additional early exits use signed moves from the fill, positive for a gain on the chosen side.

* For **trail**, monitor the best gain seen so far, including the current mark. On first reaching S, raise protection to the larger of one quarter S rounded up and the best gain minus S. Continue raising it with new highs in the gain. A decline to or through that line triggers a market exit. The tighter line takes priority if the same mark crosses both it and the initial stop. A delayed fill can still lose money.
* For **stall**, inspect the first mark at least 600 seconds after entry. Exit if the trade is down at least one quarter S and the best gain has stayed strictly below half S. These comparisons use the exact fractions. A stop already reached on that mark takes priority. There is no second check.

## Worked example

A synthetic long has B of 6 and S of 4. The entry at second 6 is 5,001. The [test](../tests/test_m9_exit.py) mirrors the same moves for a short.

| Seconds from trigger | ES price | What happens |
| ---: | ---: | --- |
| 0 | 5,000.00 | Send entry |
| 6 | 5,001.00 | Enter. The initial stops are 4,995 and 4,997. |
| 9 | 5,004.00 | The three-point scalp target triggers. |
| 10 | 4,996.75 | The four-point stop triggers for `stop`. The scalp exit is already pending. |
| 12 | 4,997.25 | The scalp fills for **−$18.75** gross. |
| 15 | 5,007.00 | The first mark after second 13 fills `stop` for **+$30** gross. The base target triggers. |
| 18 | 5,008.00 | The base exit fills for **+$35** gross. |

The reason identifies which order filled. Its name alone tells us little about the realized gain or loss.

## Execution and verification

Use the [Model 7 observation clock](m7-exits.md). An entry requires at least 1,845 seconds left in the segment at the signal. Enter on the first mark at least six seconds later. End a position at its own deadline or 30 seconds before the segment ends, whichever comes first. Only marks strictly before that deadline can send a barrier order. Its first trigger is irrevocable. Fill at the first mark at least three seconds later. A scheduled time exit due sooner takes priority, with an exact tie going to the barrier. The stress delay doubles both waits. Round-trip costs are $3.72 normally and $6.22 in the higher-cost scenario.

A gap over ten seconds, a move exceeding 0.5% of the previous price or 180 seconds unchanged interrupts execution. Cancel a pending entry. Close an open position on the first usable return within its original segment, even if another order was pending. A stale price requires a changed observation. An open position without a usable exit stays unresolved. The engine stores the first trigger even when an interruption or earlier deadline determines the exit. For completed positions it measures signed gross dollars, minimum and maximum gross, and the largest peak-to-later-mark decline from the entry through the actual exit, including the wait for a fill.

Run `python -m unittest tests.test_m9_exit` with the research dependencies. An independent observation-by-observation loop checks all eight rules on 100 synthetic tapes, both directions and both delays. The [panel builder](../tools/m9_paths.py) also compares the base results with every corresponding archived Model 8 path. All fills use sampled ES prices at $5 per point. The archive cannot establish actual MES quotes or intervening highs and lows.
