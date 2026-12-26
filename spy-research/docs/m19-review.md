# V19 · What changed after challenging the full design?

**Recommendation. Keep this research offline.** The most consequential change is when the system is allowed to risk money. The original forecast tried to anticipate the response to a level. The proposed entry watches a rejection and only considers a trade back toward that level after the response starts to reverse. This mechanism could fail simply because the rebound is already spent by the time a delayed fill is possible.

[Interactive walkthrough](../artifacts/model19/report.html) · [Design before market replay](m19-plan.md) · [Instructions](m19-run.md) · [Data options](m19-data.md)

## How the group challenged the premise

The working group shared the same research question, traded objections and changed designs across rounds. Implementation was divided only after agreeing on comparable observations, clocks and payoffs. One critique changed a neighboring-level control from one tick to two because the one-tick upper bound could never disprove a benefit. Another identified that changing the stop at the same time as the entry would confound the comparison. The final challenge uses identical decision times for both rules.

| Disagreement | Evidence that mattered | Decision |
|---|---|---|
| Do we need a better classifier of rejections? | [V16](m16-results.md) added 28 inputs, including response history, wicks, pressure and peers. The screen gave up more winner dollars than it saved on losers. | Withhold the classifier from the new entry. |
| Are the event clock and loss function forcing a sparse result? | [V17](m17-results.md) covered 53,213 scheduled observations, added seven ETFs, changed the loss and relaxed the economic threshold in separate tests. Activity still clustered. | Reject the premise that turning up the score sensitivity alone fixes the system. |
| Does a good entry price supply the missing edge? | [V18](m18-results.md) found that favorable passive prices mainly offset losses on the paths where we would have been filled. An ES–MES discrepancy very rarely lasted through the delay. | Treat order selection and directional drift as separate claims. |
| Should we hold through a loss? | The gain survived repricing and removing overlaps, then disappeared on both additional tick samples. The longer hold exceeded the planned loss allowance. | Stay flat through the initial rejection. Keep a structural stop. |
| Should we wait until price returns all the way to the pivot? | A full return consumes the available target. Waiting only partway could still catch a continuing adverse move. | Test the first quarter-distance recovery at a single predefined instant. Record missed trades. |
| Does a confirming second market add information? | No real receipt-time sample has been applied to V19. The spread and remaining room constrain which trades qualify. | Compare the same ES decision with and without MES confirmation. Keep cash as another benchmark. |

These comparisons benefited from seeing earlier results. A locked follow-up limits further discretion but cannot erase that history.

## What is and is not implemented

| User goal | Current behavior and limitation |
|---|---|
| Scalp to intraday, observe every second, including overnight | [The reader](m19-stream.md) processes each completed receipt second and never waits for a minute close to check a stop. The horizon is ten minutes from contact. Maintenance, roll, holiday, data-quality and runway exclusions apply. This is offline replay. It cannot detect a move between sampled observations. |
| One to three trades most days, sometimes none | A descriptive target without a trade quota or daily cap. The V17 combined account achieved that band on 248 of 1,482 dates. V19 reserves a common ten-minute window even when no trade follows, which can suppress activity. No V19 frequency estimate is available. |
| Meaningful price zones and prior test quality | V19 trades a confirmed swing and explicit volatility-scaled contact region. The [context recorder](m19-context.md) logs prior reaction, consolidation, candle shape, close, volume, moving averages, nearby references and MES depth. They are diagnostics. Choosing among competing reference families by expected value remains unvalidated. |
| Liquidity sweep, break, rejection and retest | Earlier versions evaluated multiple patterns. V19 tests one failure of rejection in the original approach direction. It cannot identify intent behind a trade or guarantee that a sweep occurred. |
| VIX, peers, intraday GEX, Andrew Hiesinger's levels | V16 tested VIX and peers where present. V17 tested sector context. Prior [SPY observations](m15-andrew.md) and the [map challenger](m15-challenger.md) remain separate. No verified series of historical, point-in-time signed dealer positions and intraday wall changes was available. Option volume alone does not establish dealer sign. No call, inferred wall or magnet rule triggers V19. |
| Multiple contracts, staged profits and moving stops | [Earlier scaling](m9-quantity.md), [three-stage exits](m9-three-exits.md) and [dynamic stop work](m9-dynamic.md) remains separate. This experiment uses one MES, a fixed invalidation beyond the observed excursion, a pivot target and a deadline. Scaling, partial exits and trailing rules could change the distribution but would obscure what the new entry adds. |
| ML and robust risk | The historical tests have fitted trees and regressions. The new test is deliberately deterministic. Each [account](m19-account.md) starts at USD 30,000. The planned risk is $120, the session loss allowance is $300 and the balance floor is $20,000. Delays can exceed all planned losses. No order transmitter is included. |

## The most important counterargument

Write all prices in quarter-point ticks. B is the distance from the original pivot to the adverse boundary. The recovery requires z = ceil(B/4) ticks. If the MES spread is w ticks, a confirming liquidation quote and three ticks of entry room require **B ≥ z + w + 3**. At the smallest legal B of six ticks and a one-tick spread there is no extra room. A single additional tick of recovery can erase the trade.

With exactly three ticks to the target and four ticks to the stop, an unchanged quote path with no timing slippage earns $2.53 on target and loses $6.22 on stop after the $1.22 commission assumption. The break-even win rate is 71.1% if there are only those two outcomes. Under the extra two-tick stress charge, that becomes a $0.03 win or an $8.72 loss, requiring over 99.6% wins. Real prices, deadline exits and slippage change both amounts. The three-tick rule sets minimum room. It supplies almost no cushion in this example. A better result for confirmation might simply select narrower spreads or larger swings.

Another practical risk is that an event feed may be silent when a quote is unchanged. The current replay marks such seconds missing. An unpriced exposed position blocks its account. Assess coverage and loss of observation before interpreting any P&L. Report every predeclared session, including missing and idle dates. Reconcile to an external market calendar before evaluating cadence. No automated decision to release real capital follows from these reports.
