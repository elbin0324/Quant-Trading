# V15 · Can observing the same market less often change the decision?

This pilot was specified after the main V15 studies and before reviewing pilot outcomes. The partial one-second history overlaps 2026 in the other studies. It can reveal measurement problems. It cannot validate a profitable strategy.

## One source, three observation rules

Use every scheduled session file in the existing [one-second archive](m12-seconds.md), excluding the normal quarterly roll window. Preserve missing seconds. Use the one-second end-of-interval convention for the minute quality check on both streams.

1. **One second.** Run the [visit detector](m15-timing.md) on every available ES observation.
2. **Three seconds.** Keep only observations whose session second is divisible by three. Recompute the detector, gaps, levels, first contact, features, quality, entry and exit using those marks. No interpolation or alternative phase.
3. **Locked visits.** Register the three-second contacts, their levels, decisions and forecasts unchanged. At the exact same contact marks, start following the one-second path for crossing, interruption and settlement. An earlier contact that a full replay might already have detected cannot change this comparison.

The analysis uses all eligible first visits with both barriers still open on arrival. Record instantly resolved visits separately. Compare independent detector counts and active dates. For a descriptive overlap check match the same date, approach, price level and pivot times within two seconds. Keep ambiguous or unmatched episodes separate. A difference in activation changes the population. Only the locked comparison isolates the observed path after a fixed decision.

## Fixed prediction and execution

Apply the published [2026 coefficients](../artifacts/model15/learn.json) trained on 2020–25, with the [original geometry, features, penalties and approval gate](m15-learn-plan.md). No refitting. Record break, rejection, expiry, unknown, hits at or before entry, bounded score error and direction accuracy on observed crossings with half-credit for a tie. Show approvals and returns of both forecasts even if neither acts.

Use ordinary and stressed [early exits](m15-timing.md). Price each committed order at its own first observed mark after the six- or twelve-second delay. Exit on the first observed crossing plus the same delay or at 600 seconds from arrival, whichever comes first. Preserve gap handling. Cancellations earn zero. Unknown payoffs stay unknown. At ordinary execution, reprice on MES only when both exact trade closes exist. Never carry a stale MES price forward. Compare locked paths by first crossing side, delay, expiry or interruption, gross and costs, using the arrival direction for a common mechanical side. Keep missing endpoints visible.

This is an observation and execution diagnostic on overlapping opportunities. Plain counts and paired differences describe the small sample. There is no account replay, significance screen or parameter search. The source has one-second transaction closes. It lacks quote sides, queueing information and the sequence of ticks within each second.
