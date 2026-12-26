# Model 9 · Joint decisions about entries, profit taking and stops

This plan precedes any new portfolio comparison. The same dates informed earlier research. The exercise is historical and cannot provide an untouched forward test. Use a simulated USD 30,000 account and one Micro E-mini S&P 500 contract at $5 per index point. No orders, broker access or purchases.

## Signal, risk and exits

Use the option-independent ES contacts that generated Model 8 reactions. A contact with no original signal is outside the sample. Retain its original sweep, rejection, break and retest clocks. An observed rejection, including an early sweep, opposes the incoming direction. A break or successful retest follows it. After a confirmed rejection a newly sustained acceptance across the band can signal a failed rejection. After a break, a confirmed return through the band can signal a failed breakout. Only the new observation can change the side. No earlier entry is relabeled using what happened later. Multiple decisions can share the same contact. Group them in a single chronological account. Do not use the GEX overlays.

Use the eight exit methods below, with identical entry delays. B is the Model 8 volatility distance of 6–20 points. S uses the adverse extreme seen from contact through decision and the adverse band edge, buffered for volatility and bounded at 4–20 points. Freeze widths in quarter points before entry. Translate distances to prices at the actual delayed mark. Flag truncation of S. Positions remain indivisible.

| Method, in tie order | Stop | Profit taking | Maximum time |
| --- | --- | --- | ---: |
| base | B | B | 90 min |
| stop | S | B | 90 min |
| uncap | B | No fixed target | 90 min |
| runner | S | No fixed target | 90 min |
| scalp | S | Half B, rounded outward | 90 min |
| trail | S | From +S, protect at least a quarter S and trail one S behind best | 90 min |
| stall | S | At ten minutes exit a losing trade down at least a quarter S if it never gained half S | 90 min |
| quick | S | Half B, rounded outward | 10 min |

Follow the original segment cutoff, data gaps and stale-price safeguards. Evaluate barriers on observed marks, generally three seconds apart, including between minute closes. Submit at least six seconds before entry and wait three seconds after a barrier decision for a market exit. Charge $3.72 per round trip. Stress with $6.22, doubled delays, and both. Keep original scores and thresholds under stress. A simulation fill can exceed planned risk. No claim of fill quality at actual MES quotes. Check the separate partial one-second feed independently.

## Forecasts and comparisons

Train annually on 2020 onward through September of the prior year. Use that last quarter exclusively to start thresholds. Forecast probability of positive gross and conditional magnitudes for each method, using a shared set of resolved observations. Predict both simple and full base payoffs. Each full forecast receives a setup-specific adjustment relative to base using paired historical payoffs. Require a positive simultaneous lower bound on improvement for the family, shrunk toward zero, and positive conditional advantage before switching. The decision score is base gross plus the smaller of the two advantages. Choose the highest score, favoring the earliest method on ties. This policy is **joint**. Any lack of switches is a result. No reduction of the confidence requirement after seeing results.

* **base** scores and exits using the full base fit. **simple** uses the simpler base fit and base exit. **first** takes the first feasible conventional signal with base exits and no score screen.
* **rule** predicts the gross value of quick for rejection and failed breakout, runner for the other three families. It uses its own threshold. This tests a fixed trading hypothesis without asking the selector to approve a switch.
* **switch** uses the base score and threshold with the exit that joint selected. Compare it to base to isolate exit changes. Compare joint to switch to isolate timing and participation changes.
* **fix_METHOD** uses the joint screen while forcing that exit on every eligible order. Report the eight alternatives on the original joint entries and with chronological rerouting, including winners surrendered, losses rescued and interrupted paths. Separately apply the menu to the old Model 8 trades and rerun its own original entry forecasts. No selection from the table of alternatives.

Use the first qualifying trigger per trading window, starting at 18:00 the prior evening, 09:30 and 12:30 Eastern. Require forecast gross less $3.72 to exceed both zero and the 25th percentile of the prior 63 observed dates' peak net scores within that window, with at least 20 earlier observations. Use independently computed thresholds for joint, base, simple and rule. Sort by date, ascending trigger, descending net score, earlier contact and then lexical plan. For first use score and threshold zero and bypass the screen. One position, five-minute cooldown, fresh contact at or after release. No new order with realized equity below $20,000 or planned loss with costs above the lesser of $120 and $300 plus realized session net. A gap, cancelled order or unresolved trade blocks the rest of that date.

## Decision

Freeze source and development outputs for 2021–23 before evaluating 2024, then January 2025 through December 11, 2026. Rerun the annual fits without changing the methodology. Restart all accounts in each period. Keep all full scheduled dates, including idle dates. Run standard and combined stress in all accounts and separate higher costs and delay in joint.

Require every gate for joint. Require 1–3 completed trades per scheduled date on average and trades on at least 80% of dates in every year, no day above three. No unresolved joint orders, positive ordinary and combined stress totals in development and validation, positive ordinary net in each recent year, positive recent net across all stress settings, recent ordinary realized drawdown below $3,000 and recent ordinary net positive after removing the best two days. Require strictly positive lower 95% bounds on recent ordinary mean daily net and on improvement over both base and first, computed on matched full dates with 5,000 resamples of calendar months. This is a test of whether joint improves upon both controls. A positive portfolio identical to base cannot establish an exit selection benefit. Report gross prediction and probability errors alongside account results. All other comparisons are diagnostics. No promotion based on the best observed historical result.
