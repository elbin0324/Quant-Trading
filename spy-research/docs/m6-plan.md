# Model 6 · A decision at contact

This plan precedes first portfolio results. All trading stays disabled. Use the private full-session ES snapshot archive and one simulated MES in an independent USD 30,000 account per policy, period and scenario. The 2019 minute series supplies prior context. Train in 2020, develop on 2021–23, validate on 2024, and compare from January 2025 through December 11, 2026. All of these dates have been seen in earlier research. The exercise is retrospective.

## Decision after debate

The execution designer wanted to change stops and targets when the trade thesis changes. The statistical objection was that changing side, filtering, exit shape and time together would hide the cause. Preserve three same-direction comparisons and three complete alternative strategies. The options researcher argued that a standalone put strike deserves a test even away from chart levels. Give it its own control account. Centralize selection, capital and order state. Every attempt reserves the account until it resolves.

Evaluate at the first fresh ES contact on a qualifying approach to a published zone. Use the Model 5 clock, quality checks, regular and extended sessions, and Model 4 approach, candle and history calculations. Require strength at least four, a fresh observed entry after leaving by at least the approach threshold, and no repeated main signal within eight minutes near the same price. Include contacts that never produce a conventional confirmation. Freeze levels and ATR at contact. Observe each subsequent available mark, without interpolation. Require 1,845 seconds before segment close and a 10-minute stop distance D of max(3 points, 2 ATR) rounded up to a tick and capped by exclusion at 20 points.

| Plan | Direction and entry condition | Exit rule |
| --- | --- | --- |
| Touch | Oppose approach immediately | D stop, ten minutes from touch |
| Delay | Same after 30 seconds | Same |
| Reject | Same after sustained rejection by four minutes | Same |
| Sweep | Return through near edge after far-edge breach before acceptance | Beyond extreme, target 1.5 D, fifteen minutes |
| Break | Follow sustained acceptance | Inside edge, trailing after 1 D, target 3 D, thirty minutes |
| Retest | Follow renewed acceptance after departure and return | Beyond retest, target 2 D, thirty minutes |

All deadlines start at touch. The structural plans cap initial stop risk at D from fill. The entry delay is six seconds, exits on observed stop or target wait three seconds subject to the deadline. Charge $3.72 per completed round trip, then test $6.22, doubled delays and both changes. Untriggered and cancelled attempts earn zero. Flag unresolved trades separately. Wait five minutes after a fill closes, release an untriggered watch after its expiry, and lock the session after a gap, cancellation or unresolved fill. Limit fills to three a session, planned risk to $120 per trade and $300 plus realized session net remaining, and suspend below $20,000. Losses can exceed plans.

## Model and evidence

Predict each plan’s expected net dollars including waiting and skipped outcomes. Fit ridge and randomized trees on earlier contacts. At each January and July refit, use strictly earlier out-of-fold predictions to calibrate the two deviations from each historical plan mean. Apply calendar discounting without realized event counts. Choose the highest positive calibrated net value, using table order for ties. Cash pays zero. Compare the same ranking forced to act, the best of touch and delay forced to act, both raw learners with a zero threshold and all six fixed plans. These are diagnostics. None can replace the primary engine in this experiment.

Compare predeclared prior cash extremes with shifted prices, and a separate fixed 09:45 Eastern downside SPY put wall with a matched strike. Watch through 16:00. Use the first eligible inward-range approach to the high or low and downward approach to put strikes, keeping matched menus only. Apply the touch plan in independent accounts including zero activity dates. Requiring both prices to be reached would bias the comparison. Track five-minute change at the fixed strike. This measures repricing of lagged open interest and implied volatility. It cannot identify intraday inventory or signed dealer exposure. Treat all mechanism comparisons as exploratory.

Qualify the engine only on positive ordinary net in both development and validation, at least 150 and 50 closes respectively, positive combined net with both stresses, and zero unresolved orders under all scenarios. Freeze sources, fit hashes and decision before the final comparison. Even if unqualified, replay the same engine. A passing historical result also requires 100 final closes, gains separately in both years and under each stress, ordinary closed-equity drawdown below $3,000, no unresolved orders and positive lower 95% bounds for both daily net and improvement over touch. Use the Model 4 whole-month bootstrap including idle dates. No tuning on the final years. A pass would still require new independent forward evidence.
