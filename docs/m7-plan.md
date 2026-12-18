# Model 7 · Do level reactions predict a tradable direction?

This design precedes the first Model 7 portfolio replay. The years have already been studied, including through 6C. Treat every result as historical research. Simulate one MES on a USD 30,000 account with ES marks. Keep trading disabled.

## What has to change

The previous model met the participation goal by ranking before costs. Only four of 957 latest trades had enough forecast movement to pay the round trip. The replacement has to clear costs **and** meet the daily objective in the same account. The three earlier periods retain separate capital. Use 2020 for initial history, 2021–23 for development, 2024 for validation and January 2025 through December 11, 2026 for the final comparison. Freeze the source, choice and evidence before evaluating the last two periods. Do not search the late years for a better rule.

## The decision

Wait for a sweep, sustained rejection, accepted break or retest at a qualified level. Exclude raw touches and timer-only entries. At that instant compare long, short and cash. Use the existing first-contact zones, rival levels, earlier observations, quote quality screen and observed trigger conditions. Use contact features and reaction history through the trigger, new trend and pressure measurements, other index futures, the cash session clock and lagged volatility and tail-risk data. SPY option estimates measure unsigned concentrations. No signed dealer position is available.

Freeze symmetric upside and downside distances at six times the contact volatility scale, rounded up to a tick and limited to 6–20 points. Apply the barriers relative to the delayed fill. Exit on the first observed breach with market latency or after 90 minutes, whichever instruction is due first. Require 1,845 seconds in the trading segment before accepting a trigger and time out 30 seconds before the break if sooner. A matched long and short have identical holding times and opposite gross dollars. Entry waits six seconds, barrier exits wait three. Charge $3.72 per round trip and separately test $6.22, doubled delays and both together. A missed fill earns zero. Omit unresolved outcomes from fitting only.

## Estimation and choice

Fit once per year through the preceding September. Reserve October–December for initializing score thresholds with the same model. Use a two-year calendar half-life. Discount crowding using only earlier triggers over the prior 30 minutes and current simultaneous trigger count. Do not weight by future contact density. Fit two supervised estimates of realized long gross divided by planned dollar risk.

* The linear model uses standardized trend, risk, relative volume, regime interactions, technical reaction and clock predictors with fixed ridge regularization.
* The nonlinear model averages 96 shallow trees. Use separate months to learn splits and leaf values. Half the trees predict in approach orientation, half in absolute market orientation. Apply a zero prior to each leaf.

Compare the equal-weight average and the two individual estimates on development only. Predict long and short gross as exact opposites. Rank by absolute predicted gross dollars less $3.72. Pick the policy with the highest lower 95% bound on mean daily net among those meeting every development year's cadence and with resolved trades. If none meets cadence, prefer more passing years, then higher worst annual participation, then the lower bound. Break ties in order of blend, linear, trees. Passing development also requires positive ordinary and combined-stress net. Always take the chosen policy through both later periods and show all diagnostics as comparisons. Do not substitute a later winner.

## Participation and economics

Take the first feasible positive forecast clearing the 25th percentile of earlier daily maximum net forecasts in its window. Keep up to 63 earlier dates with opportunities per window, requiring at least 20. Never use today's maximum. Keep the 6C windows (18:00–09:30, 09:30–12:30, 12:30–17:00 Eastern), one fill per window, three maximum per session, one position, five-minute cooldown and fresh contact. Clock assignment uses the trigger. Resolve ties by forecast, earliest contact and fixed plan order. Apply $120 planned loss per position and $300 plus daily net remaining risk, and suspend below $20,000. A gap, cancellation or unresolved position locks the session.

Require 1–3 completed trades per scheduled day on average, 1–3 on at least 80% of scheduled full days every year including idle dates, no more than three on any day and zero unresolved orders. Require positive validation ordinary and combined-stress net. Require positive net separately in both final years and all final stresses, ordinary drawdown below $3,000, and strictly positive lower 95% whole-month bootstrap bounds for daily net and daily improvement over the same signals taken long. Replay the long control with its own risk ledger. Also measure opposite-side and drift results at identical fills, keeping these diagnostic comparisons separate. Report frequency failure even if a subset looks profitable. No historical result alone permits live deployment.
