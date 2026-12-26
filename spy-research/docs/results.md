# Prototype 01 · Research decision

**Stay flat.** None of the tested Nasdaq price rules justified risking real money. The bid/ask breakout is a separate, unvalidated hypothesis. The next useful evidence is an independent recording of actual MNQ quotes with sizes from a dated contract.

All numbers are simulated USD for one micro contract. They exclude data subscriptions, taxes, borrowing, FX, and account-specific margin. Treat the tests separately. Their market observations overlap.

| Study | Evaluation window | Trades | Net USD | Maximum closed drawdown |
| --- | --- | ---: | ---: | ---: |
| [Seconds model](seconds.md), eight-tick entry threshold | 2023–25 | 0 | 0 | 0 |
| Same model, two-tick sensitivity | 2023–25 | 2,303 | −7,271.16 | 7,421.48 |
| [High-volume continuation](participation.md) | 19 Dec 2022 – 12 Nov 2025 | 2,809 | −9,218.48 | 9,387.28 |
| [Minute reversal](protocol.md) | 11 Nov – 11 Dec 2026 | 234 | −1,326.98 | 1,375.88 |

## What the three-year test showed

[Thinkorswim snapshots](snapshots.md) of NQ, the larger contract, allowed a test of a 60-second price forecast with approximately three-second observations and assumed MNQ costs. This study cannot establish what was executable in MNQ. We trained on 752,207 windows in 2021–22. There were 5,642,505 test observations in 2023–25 and 1,101,739 decision points. There was usable coverage on 725 of 744 scheduled full sessions. Nineteen days without decisions contributed zero, leaving 97.42% of the possible decision slots.

The largest forecast magnitude was 6.94 ticks. The base rule required eight ticks to leave room above estimated friction of 6.44 ticks. No signal qualified. Zero trades cannot establish a positive or negative trading edge.

Lowering the forecast threshold to two ticks was a prespecified diagnostic. Execution still cost two ticks per fill plus USD 0.61 per side. Holding the same entries, exits and trade directions fixed isolates how costs affected the results.

| Cash flow | Total USD | Per round trip |
| --- | ---: | ---: |
| Price change before modeled costs | +144.50 | +0.063 |
| Commission and other fees | −2,809.66 | −1.22 |
| Estimated spread and slippage | −4,606.00 | −2.00 |
| **Net** | **−7,271.16** | **−3.157** |

Even with zero price friction the fees leave a USD 2,665.16 loss. The diagnostic lost USD 1,447.88 in 2023, USD 2,767.64 in 2024 and USD 3,055.64 in 2025. Median hold was 60 seconds. The estimated 95% interval for mean pre-cost profit per trade was **−USD 1.03 to +USD 1.16**. The paired bootstrap resamples five-session blocks 5,000 times and divides each block sample's gross dollars by its total number of trades. The result depends on this short-dependence assumption. Trading-day count is a better guide to precision than the number of overlapping 60-second predictions.

### Checks after the main run

- **Forecast error.** Where the outcome could be observed without a gap, root mean squared error was 36.17194 ticks versus 36.17134 ticks for predicting zero change. These are uncapped forward changes. The model adds no meaningful predictive accuracy on this metric. The report includes results by score band and block-resampled intervals. Choosing a threshold from those bins would reuse the test set.
- **Stale prints.** Twenty training days and 25 test days contained at least a minute without a price change. Four June 2021 sessions were entirely flat. A separate refit excluding all such days produced zero base entries and a USD 8,236.88 loss on 2,279 diagnostic trades over 700 remaining test sessions. Excluding days this way uses hindsight. It only checks sensitivity to possible feed problems.
- **Delay stress.** The longer delay requires a sample after six seconds and retains the six-second expiry. It can change fill counts. Since the base rule took no trades, cost or latency changes applied to that rule provide no evidence of robustness.

## What the MNQ minute bars showed

The [contract dataset](outrights.md) covers 17 November 2022 through 12 November 2025 after the first day supplies volume. This is five days short of three calendar years. Each session uses the prior observed session's most active outright. Among 742 full sessions, the first 20 supplied reference volume. The three-minute continuation rule entered on 634 of 722 test days. It lost USD 173.50 even before costs. With costs, the mean daily result was −USD 12.77 with a 95% ten-session block interval of −USD 18.21 to −USD 7.62. One extra tick per fill reduced net to −USD 11,752.88.

The USD 150 daily entry check did not cap losses. Twenty-six days lost more than that amount and the worst lost USD 355.72. This research rule uses timed exits. A position can move considerably before its scheduled exit.

For the [separate 63-session pilot](bars.md), ridge regression never cleared its validation threshold. The reversal rule lost USD 882.12 in validation and failed before the final test. Its holdout results are diagnostic. Thirty-three of 234 trades touched both stop and target within the same minute. Giving targets priority turned the loss into a USD 1,406.62 gain on 329 trades. Order of exits changes later risk limits and entries. Minute bars cannot resolve that sequence. A separate check of the same baseline entries, exited at the open three minutes later without intermediate barriers, lost an average USD 10.81 after costs. Those hypothetical positions can overlap.

## Decisions after independent review

The review considered a SPY strategy based on closing-auction imbalances. A move in SPY is a noisy proxy for signed orders in its constituents. [NYSE changed which orders appear in its 15:50 disclosure in August 2024](https://www.nyse.com/data-insights/nyse-closing-auction-price-discovery-opportunities-reach-new-highs). The three-year window spans that change. We deferred the idea and kept one Nasdaq prototype. We also changed the simulator to honor committed entries when spreads widen during latency and added regression tests.

The pilot informed the later research questions. Validation rules for each experiment were fixed before evaluating its own returns. The histories were inspected for data quality and cannot serve as fresh holdouts for future redesigns. The results establish no guarantee about future profits or losses. The relevant next test is [quote replay](execution.md) on fresh MNQ data. Do not tune the model on these reports and call that a new evaluation.
