# V19 · What was observable at the recovery?

Each entry in `events` contains a `context` record alongside the frozen watch and the signal. **Only the [registered rule](m19-plan.md) determines entry.** These measurements show what a chart or quote review could have known at that moment. No model estimates a probability from them.

## Clock and prices

The [context function](../quant/m19_context.py) stops at the first recovery decision, including a recovery rejected for insufficient room, overshoot or absent MES quotes. If no recovery decision exists, it stops at the original contact. The field `reference` identifies the clock and `asof_s` is its whole-second boundary from the prior 18:00 Eastern. Each packet must arrive before its boundary. Later data cannot change the record.

All prices and distances are integer quarter-point ticks. Multiply by 0.25 for index points. A signed displacement is multiplied by d, the original direction toward the pivot. For a buyer an increase is positive. For a seller a decrease is positive. For distances to reference levels a positive value means ahead in the trade direction.

Only consecutive observed ES seconds are used, up to 30 minutes before contact plus the decision path. A missing ES second ends the backward scan. Unobserved windows and ratios with a zero denominator return null. A quiet market may consequently have little recorded context. A missing MES book does not erase available ES history.

## The chart at that instant

* **Recent candle.** `short_bar` uses the last 60 completed seconds ending at the selected boundary. `baseline_bar` uses the 300 seconds immediately preceding those 60. These are trailing windows. The open, high, low and close come from the observed ES Last prices at second boundaries. A wick can miss movement within a second. Upper and lower wicks are ordinary unsigned lengths. Close location runs from zero at the low to one at the high. A strict excursion beyond the pivot followed by a close on the original side sets `crossed_and_closed_inside`.
* **Compression and volume.** The recent range and volume ratios compare the last 60 seconds to the mean of the five preceding 60-second windows. `range_overlap` is the fraction of the recent high-low interval inside the preceding five-minute interval. These continuous measurements avoid defining another entry threshold. Volume sums the reported sizes of fresh ES Last messages. Unknown size makes the window volume null. Consolidation, missing prints and changes in message delivery can affect these measurements. Neither contract aggressor nor hidden liquidity is observed.
* **Nearby prices.** The 5-minute and 15-minute simple averages use trailing one-minute closes ending at the boundary, then 60, 120 and further seconds back. Require the complete history for each average, then round to the nearest tick. `nearby` includes these averages and the high and low of the 900 observed seconds immediately before first contact when available. Sort by absolute distance to current ES, then name. `between` identifies a reference strictly between the current price and the pivot. A nearby reference never moves the stop or target.
* **Prior response.** On the same pivot P and approach sign d, count completed earlier approaches from below −z to at least −z in d × (ES − P), followed by a retreat to −B or lower. Here B is the frozen half excursion in ticks and z is B/4 rounded up. This diagnostic radius can differ from the original detector's contact band. The scan excludes the current contact and its subsequent prices. It can include the original pivot formation, so a prior response need not be independent evidence. The most recent completed episode records its candle, elapsed time since retreat, volume and maximum penetration beyond P. `observed_seconds` shows how much pre-contact history supported the count.

## Which part of the move was already spent?

For a recovery, `reaction` covers the first adverse crossing through the decision, inclusive. It reports the price at the crossing, the first occurrence of the worst price, how far it overshot the adverse boundary, the elapsed seconds and the rebound from that extreme. `unearned_ticks` measures the signed move from the observed crossing price to the decision. Both the overshoot and partial recovery precede entry. The eventual fill can consume more room.

The MES fields use the current bid, ask, width and displayed sizes. The signed depth imbalance is d × (bid size − ask size)/(bid size + ask size). `signed_depth_change` subtracts the imbalance observed at the first adverse crossing from the decision imbalance. Both endpoints must be present. This is a difference between two visible book snapshots. It cannot distinguish trades, additions, cancellations or skipped updates.

For a long, the current entry price is the ask and the liquidation price is the bid. Reverse these for a short. Entry room is the distance to P from that current entry side. At a confirmed recovery the liquidation side has advanced by at least z ticks from the adverse boundary. With width w, entry room is therefore at most B − z − w, reported as `room_after_confirmation_ticks`. The requirement of three ticks of room makes confirmation impossible when that maximum is below three. This mechanical relationship can change the trade mix independently of any cross-market predictive signal.

The synthetic long fixture uses P = 24,028 ticks and B = 8. It crosses the adverse price at 24,020, slips to 24,017 and recovers to 24,022. The five-tick rebound includes only two ticks of advancement from the crossing. The invented 24,022 bid and 24,023 ask leave five ticks to the pivot, exactly the maximum at z = 2 and w = 1. This is a check of the arithmetic only.

## Checks

Run `python -m unittest tests.test_m19_context` for the two signs, unchanged logs after appending future frames, missing data, flat prices, prior reactions and quote geometry. The synthetic replay runs with the research dependencies using `python -m tools.m19_replay --fixture`.
