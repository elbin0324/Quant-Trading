# Model 1 · Conditional payoff of a SPY bracket

Design locked before computing the outcomes of this new model. Earlier research has already inspected overlapping markets and dates including 2023–25. These historical estimates are exploratory. No order routing or account access. Cash is a valid decision. Assess the design as specified even if it seldom trades.

## Instrument and observation clock

SPY shares, hypothetical 100-share long or short, USD. Evaluate January 2020 through the latest verifiable completed 2026 session, with the requested calendar through December 16, 2026. Explicitly report absent periods. Restrict to scheduled full XNYS sessions, including cash days. No overnight holdings. Inspect 171 clocks per full day from 10:05 through 15:45 Eastern at two-minute steps. At boundary t, the most recent bar is t−1. Allow a full minute of reaction time and enter at the open of t+1. The delayed version waits one more minute.

Use 2013 for warmup and start estimation in 2014. Require 20 earlier complete full sessions for context. Allow isolated missing dates, reset the history after a gap of more than five consecutive incomplete dates. Reject malformed or duplicated minutes and consume the uninterrupted prefix only. Never screen a signal on future completeness. If a selected trade runs into missing data, disclose it as unresolved, suspend entries for the day and fail the deployment check. A halt cannot create an assumed fill.

## Information at a decision

1. Include trend and rejection over multiple horizons, prior levels, opening range, confirmed pivots, VWAP, volatility, range compression, direction of pressure, same-clock volume, breakouts, sweeps, pushes and retests. Build the level before evaluating its breach. A bar does not identify whose orders initiated a move. Treat chart formations as features, avoiding hard conjunctions of rare events.
2. Add a distinct options expert using [lagged SPY books](sp-gamma-protocol.md). Require the previous two scheduled full-session chains and previous session close. Calculate separate call and put concentrations, distance, shifts, strike distribution around spot, common-contract OI change, expiry weight and sensitivity to time and spot. Reprice the old wall at its old clock and price before observing the subsequent rejection. Test interactions with volume, price direction and chart levels. Do not infer dealer signs. Use the chart expert alone when this context is missing. Never forward-fill old exposures. No options from the decision date.
3. Use a common price unit R in dollars per share, the larger of four cents and 70% of the last ten bars' mean true range plus 30% of its prior 20-session same-clock median. Compute at t, preserve unrounded R for fitting. We favor the minute feed for the seven-calendar-year study. Earlier synchronized three-second SPY and futures snapshots exist only for 2021–25. Use them separately for an execution check where possible.

## Compare the exit along with the side

For each of the two sides evaluate the following actions on the same clocks. Round finite distances up to a whole cent before applying them to the reference entry open.

| Policy | Stop | Profit target | Maximum hold |
| --- | ---: | ---: | ---: |
| Quick | 1.25 R | 1.75 R | 3 minutes |
| Runner | 1.80 R | 3.00 R | 8 minutes |
| Timed | None | None | 5 minutes |

Allow gap losses. Require one cent of penetration before crediting a target, cap its price, and resolve an ambiguous bar against the trader. Also show opposite ordering on identical actions. No opening beyond a target is paid better than the target. Use no future intrabar range at a time exit. Charge the SPY commission and sale reserves from the [cost protocol](sp-protocol.md), plus one cent per share per fill. Stress two cents per fill without changing the original decision hurdle. Gross labels exclude fees. Simulation applies fees exactly once.

## Fit, calibrate, decide

Fit two experts, chart alone and chart with options. Each predicts the six gross action payoffs in units of R. Clip training responses to ±6. For each exit separate directional value (long minus short over two) and common path value (long plus short over two). Fit both jointly with a 60% multi-response ridge (standardized predictors winsorized at ±5, mean squared loss plus 0.04 slope penalty) and 40% extremely randomized trees (48 trees, depth 7, minimum 256 samples per leaf, at most 50,000 bootstrapped rows per tree, a quarter of candidate inputs per split, seed 20417). Shrink each directional estimate 25% toward the mean direction across the three exits. No searching for a winning hyperparameter. Reassemble action values, blending the options expert equally with the chart expert on available rows.

Use annual expanding walk-forward training. Every target and feature normalization used for year Y ends at December Y−1 or earlier. Start generating cross-fitted predictions in 2017. For each subsequent year, compute a single selection calibration slope on earlier years' chosen gross predictions and corresponding realized normalized outcomes. Maximize predicted gross value before costs for this calibration sample. Clip realized normalized outcomes at ±6 only for estimation, constrain the no-intercept slope to [0,1] and shrink toward 0.5 with 25 squared prediction units of prior weight. Freeze that scalar before trading each year. Use separate calibrations for the chart-only and integrated policies. Report calibration and opportunity counts.

Choose the action with highest calibrated expected net dollars after decision-time estimated round-trip costs on 100 shares. Require at least USD 1 of predicted net. Limit to eight attempts a day and one position at a time. Stay flat through the exit bar, wait at least two further minutes after that bar's start, and stop new entries after USD 150 of realized daily loss. The limit cannot cap a gap or an individual loss. Costs or latency stress can change subsequent eligibility through this rule.

## Comparisons and uncertainty

Keep the full combination primary. Compare the chart-only model, each single exit with direction reselected, an uncalibrated policy, double friction, additional delay, reversed ambiguous ordering and no trades. Include a turnover diagnostic taking the best predicted action every 30 minutes without the USD 1 hurdle, retaining risk limits. On a common set of entries and sides also replay every exit without changing subsequent signals. That matched comparison is a diagnostic and may create overlaps. Show stop/target counts, unresolved outcomes, period coverage, annual P&L, drawdown, active days, removing best day and best month, and 95% daily mean and paired intervals from 5,000 circular blocks of three months, seed 20417. Report 2026 separately and disclose coverage of any missing periods.

Require at least 100 trades, 24 active months, 90% schedule coverage, no unresolved primary legs, positive net in each complete year, both positive lower bounds versus cash and chart alone, survival of both execution stresses and positive net excluding the best month. A pass would only justify a new prospective paper test. Other specifications cannot replace the primary after scoring.
