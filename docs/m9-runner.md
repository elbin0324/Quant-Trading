# Model 9 · Managing the second contract after a partial exit

The [two-stage study](m9-dynamic.md) has a second decision only when the first contract actually exits at its target order and the second contract remains open with no stop pending. The [replay](../quant/m9_runner.py) measures all four available actions from that same mark. No additional contracts enter the position.

## When the decision is available

Both contracts enter at the same price and start with the same [stop distance S](m9-exits.md). While the first target order waits for its fill, protection on the second contract stays active. A stop on the second contract that triggered **before or at** the first fill takes precedence. If both contracts have already exited, or the first contract exits for any other reason, all alternatives keep the original second-leg path.

A target order can fill below the entry on a long or above it on a short. The opportunity to act still exists if the other contract is free. The sign of the first contract's profit plays no role in eligibility. Nor does the existence of a usable price later in the session.

## Four choices

Measure the gain in points from the common entry, taking a rise as positive for a long and a fall as positive for a short.

| Action | What happens to the remaining MES |
| --- | --- |
| Hold | Keep the original protective stop and time limit. |
| Lock | Raise the stop to the gain that would cover one round trip, rounded up to a quarter point. |
| Close | Submit a market exit immediately at the first fill. Wait for the next eligible execution mark. |
| Trail | Protect at least the same gain as Lock. Raise the stop as the best gain since the first fill increases. |

The fee threshold is 0.75 point for $3.72 in costs and 1.25 points for $6.22. The trail distance is the larger of half the original S and 1.5 times the average true range observed at contact, rounded up to 0.25 point. At each mark take the higher of the fee threshold and the best gain **from the first fill onward** minus that distance. The earlier target touch cannot set the peak. If a stop is already reached at the fill, send the exit then.

An exit waits at least three seconds, or six under stress, even for Close. The first submitted order is irrevocable. The earlier of 90 minutes from the common entry and 30 seconds before the segment ends remains the deadline. A market exit ready exactly at the deadline wins the tie. An interruption takes precedence under the [original execution rules](m7-exits.md). No rule guarantees a particular price. The lock control preserves the [existing tightening comparison](m9-partial.md) when time or an interruption determines the fill.

## Example on synthetic observations

Two long MES entered at 5,000.00 at second 6. Each initially risks four points, and the target is three points above entry. Observed ATR is one point, so the trail distance is two. The target triggers at second 9. The first contract exits at 5,004.00 at second 12. That fill earns $20 gross. Only then can the second decision occur.

| Seconds from signal | ES price | Second-contract action |
| ---: | ---: | --- |
| 12 | 5,004.00 | Close submits an order. Trail starts at 5,002.00. |
| 15 | 5,006.00 | Close fills. Trail rises to 5,004.00. |
| 18 | 5,005.00 | Trail stays at 5,004.00. |
| 21 | 5,004.00 | Trail triggers. |
| 24 | 5,003.00 | Trail fills. |
| 27 | 5,000.75 | Lock triggers. |
| 30 | 4,995.00 | Lock fills. Hold triggers the initial stop. |
| 33 | 4,994.00 | Hold fills. |

After $7.44 in combined costs the two contracts net +$42.56 for Close, +$27.56 for Trail, −$12.44 for Lock and −$17.44 for Hold. Choosing Close when the first contract fills requires a separate order. The later price at 5,006.00 would have been unknown at that decision.

The [tests](../tests/test_m9_runner.py) check this example in both directions. They also cover preexisting stops, target fills at a loss, session cutoffs, gaps, exact ties and delayed prices. On 120 irregular synthetic tapes at both delays they compare the original tightening rule and the full two-leg settlement, and repeat the eligibility check with prices truncated at the first fill. Run `python -m unittest tests.test_m9_runner` with the research dependencies.
