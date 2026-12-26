# Three MES with moving stops

This historical comparison uses one simulated entry for three whole MES contracts. Each contract starts with the same structural stop S. The first has a target A equal to half the volatility distance B, rounded up to a quarter point. The second targets B. The third has no fixed target. All three retain the [original clock and interruption rules](m9-exits.md).

The following distances are measured from the delayed entry in the direction of profit. For a short position a higher level of protected profit means a lower stop price. Each rule can tighten a stop and can never loosen it.

| Rule | Before the first sale | After the first target fills | After the second target fills |
| --- | --- | --- | --- |
| Step | Initial stop | Raise both remaining stops to cover one contract’s modeled costs each | Protect A on the last contract |
| Trail | Initial stop | Same as Step | Protect A and trail the best move since the second fill by the larger of half S and 1.5 ATRs, rounded up to a tick |
| Early | At half S of favorable movement, protect costs on every open contract. At S, also trail the best move since entry by S | Keep earlier protection and apply Step | Keep earlier protection and apply Trail |

A target touch submits a delayed market order. Only its **actual fill** activates the next step, even if the fill itself loses money. Two target fills can coincide. A stop can trigger on the fill observation itself. Any earlier order remains binding, including a stop already in flight. The tighter trailing rule starts its own high-water mark at the second fill. Early retains its separate peak from entry.

Modeled costs are $3.72 per contract under ordinary execution and $6.22 under combined stress. Covering them requires 0.75 or 1.25 points respectively at $5 per point. A stop at that level still allows a loss. The execution delay is three or six seconds after a stop decision, subject to the shared deadline and data interruptions. ES observations cannot establish the actual MES price between marks.

The [stop implementation](../quant/m9_ratchet.py) returns three leg records for [settlement](../quant/m9_three.py). Each retains its original stop for risk accounting. A raised fixed stop is recorded as `lock` and a tighter peak-based stop as `trail`. Run `python -m unittest tests.test_m9_ratchet` with the research dependencies to exercise synthetic long and short paths, simultaneous fills, pending orders, gaps and time limits.
