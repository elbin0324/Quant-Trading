# Model 4 benchmark · Buying or selling a pullback after a directional open

**Hypothesis.** When the first half hour of cash trading moves strongly in one direction and ES trades beyond the prior cash session’s main volume area in that direction, investors may still be adjusting positions. If a counter-move reaches a known level and fails, continued demand or supply could push ES further over the next hour. The [Model 3 diagnosis](m3-diagnosis.md) gives little reason to expect the first seconds of a rejection to pay for a round trip. This benchmark bets on longer follow-through.

## Frozen rule

The [score](../quant/m4_hypothesis.py) returns 1 for an eligible action and 0 otherwise. It has no dollar units. The rule was specified before examining Model 4 outcomes or signal counts.

1. Consider only [confirmed rejections](../quant/m4_touch.py) of published ES zones with strength at least 4, the detector minimum. A long requires a failed move down through support or into it. A short mirrors that condition at resistance. No entry on approach.
2. Enter from 10:00 up to but excluding 15:00 Eastern. Require an observed cash opening half hour. Its net move in the trade direction must be at least half its high-low range. Use the opening observations through the first mark at or after 10:00, with the [market feature](../quant/m4_market.py) coverage checks. A later high or low cannot change this test.
3. The signal mark must be strictly above the prior cash value area for a long or below it for a short. This is a contiguous band containing at least 70% of estimated volume around the mode, derived from minute bars. The mode lies within the band, so a positive side-adjusted distance from it plus an outside mark identifies the correct boundary. Skip missing context. The profile approximates volume by price and can use reconstructed bars.
4. Use only the [clock plan](../quant/m4_exits.py) with its fixed protective stop and nominal 60–120 minute horizon. This leaves large favorable moves uncapped, with the risk of giving gains back. The entry cutoff leaves an hour before the equity close at the signal. A position can extend beyond that close, subject to the simulator’s segment cutoff. Skip when the plan is unavailable and apply the common portfolio limits. There is no daily trade quota.

For example, an open at 5,000, a half-hour range of 4,998–5,018 and a 10:00 mark of 5,010 exactly pass the long opening test. With prior value ending at 5,004, a confirmed long rejection at a signal mark of 5,006 can qualify. A signal at 5,004 fails.

## How the idea can fail

The first move could exhaust demand, and ES could rotate back toward yesterday’s value. The prediction is that the mean signed move **from simulated fill to actual plan exit**, including stopped trades, exceeds 0.744 points per filled trade. That is the USD 3.72 round trip divided by USD 5 per MES point. A smaller or equal observed mean fails the economic test in that sample. If a whole-session uncertainty interval spans the hurdle, positive expectancy remains unproven.

The learned policy can shrink a rare trend signal toward a weak average. The fixed rule takes the opposite risk by trading every qualifying setup even where the data offer little support. Compare both on the same dates and risk limits, including inactive dates. Check sensitivity to delay and costs, and whether a handful of volatile days account for the gains. These checks assess stability without changing the rule.
