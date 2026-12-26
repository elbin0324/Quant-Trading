# Model 2 review • S&P 500 futures

**Keep it offline.** The active prototype averaged 1.98 trades per scheduled day during the final evaluation. It lost USD 5,516.23. No setup passed the strict rule's estimated profitability test. The active prototype often took the opposite side of a chart setup, and its own forecasts warned that costs would exceed the expected move.

[Open the interactive review](../artifacts/model2/report.html) · [Training and decisions](m2-fit.md) · [Candle and level rules](m2-price.md) · [Replay instructions](m2-run.md) · [Selection record](m2-selection.md)

## How to inspect a decision

Select **Active research** and open **Why this signal?** below the candlestick chart. Press Play or step by one second with the arrow keys. Blank seconds have no recorded observation. The explanation appears only when the signal is observable. Trade dates follow the futures session ending date. Evening trades are often on the preceding calendar date.

The first research entry shows why this distinction matters. At 18:23:49 Eastern on January 1, 2025, during the January 2 session, ES had fallen away from a prior swing level at 5,950. The chart setup pointed short. The paired forecast favored buying against that move. Its standardized strength of 1.835 cleared the activity cutoff of 1.796. Its estimated net return was still **−$3.40**. The simulated long entered six seconds later at 5,948.25. It stopped out at 5,943.75, half a point beyond the planned stop. The net loss was $26.22. The stricter rule passed on that opportunity.

## What changed from SPY Model 1

- The instrument is the S&P 500 futures market. Use sampled E-mini prices (ES) and the economics of one [Micro E-mini S&P 500 contract](https://www.cmegroup.com/markets/equities/sp/micro-e-mini-sandp-500.contractSpecs.html) (MES). Each 0.25 point tick is $1.25. The two instruments have distinct order books. Futures provide an evening and overnight session. The study excludes weekends, maintenance, reduced holiday sessions and the conservative 16:15–16:30 Eastern pause. It has no preferred entry hour.
- The clock checks every second. After 20 complete sampled candles, the engine considers opening ranges, overnight extremes, confirmed swings and recent ranges. It distinguishes a rejected probe, a failed break and an accepted breakout with a successful retest. It freezes a level before checking for a breach. A further tick through the completed candle and another directional advance at least three seconds later can trigger an intraminute signal. A gap or long freeze can reset the history.
- The 37 inputs include wick imbalance, body and close location, time outside the level measured by observation share, range compression, path efficiency, trigger timing, NQ, Russell 2000 futures and optional VIX changes. Only 9,560 of 18,458 final candidates had a usable VIX change. The tape does not establish true traded volume, order flow or resting liquidity. This model omits options gamma. Mapping lagged SPY walls to undated ES levels without a reliable basis and matching option data could introduce false signals. The earlier SPY gamma study remains available separately.
- A ridge model and a model with nonlinear feature interactions price the chart direction. A third model learns when to follow or fade it by independently simulating both paths. [The equations](m2-fit.md) describe the normalization, regularization, annual calibration and diagnostic activity rule. ML fits are fixed for each year and use only prior years. No automatic tuning runs while the monitor is open.
- Regular entry waits six seconds. The first two models use volatility-scaled bracket exits lasting 8–30 minutes. The [paired model](m2-pair.md) uses wider stops with a maximum 45-minute hold. The pullback diagnostic waits for an adverse excursion and recovery before a delayed market entry. Realized losses can exceed the planned $60 mark-to-stop risk. Portfolio rules allow one position, a ten-minute cooldown, up to three fills and five attempts, and no new entries once realized daily losses reach $100.

## Design and iterations

Two independent Astra 6.3 Max co-designers challenged the chart and statistical rules. Their original preference for SPY changed when the source audit located overnight ES observations. They rejected reliance on unverified volume and passive fills. An independent review caught a shortened July 3 session in development. A second calendar check removed the corresponding dates throughout the study. Both designers reproduced the validation choice before final evaluation.

The [protocol](m2-protocol.md) was committed at 8ef1024. The first chart and statistical implementations are preserved at cd84e67. The amendment at eb59255 preceded 2024 validation. The [selection](m2-selection.md) at 17fb0e1 preceded 2025–26 evaluation. We examined overlapping calendar years in earlier projects, so the final period is a historical test of the frozen Model 2 rules. It is not an independent live trial.

| Round | What the test established |
| --- | --- |
| 2020 and 2021 | Initial model estimation and out-of-year calibration. No fitted strategy performance claimed in these years. |
| 2022–23 | Taking the earliest setups used the daily allowance overnight. Linear ranking lost $3,350.73 and nonlinear ranking lost $3,578.29. Both cost filters stayed flat. |
| Follow or fade | Modeling the two sides and allowing a longer hold raised ranked gross to +$1,750.00. The same 767 trades lost $1,103.24 after costs. |
| Wait for a pullback | On those development dates the revised entry cut fills to 354. Total loss declined to $783.13 while loss per fill rose from $1.44 to $2.21. We kept it as a diagnostic. |
| 2024 validation | The cost-filtered rules tied at zero trades. The fixed tie-break selected linear. Only the activity comparison met the frequency requirements. It lost $1,511.57. |
| 2025–26 evaluation | Two frozen rules, with no further selection. The 2026 refit used the elapsed 2025 data. Both portfolios failed to establish a tradable advantage. |

## Final results

One simulated micro contract in USD. Data end December 11, 2026. Missing sessions count as cash. The active model selects unusually strong directional predictions for the current trading hours and risk band even when expected net profit is negative. The strict model requires both a sufficiently high historical rank and a positive net forecast. Switching dashboard modes changes the model as well as the entry condition.

| Final comparison | Trades | Gross | Net | 95% interval for mean daily net |
| --- | ---: | ---: | ---: | ---: |
| Selected strict linear | 0 | 0 | 0 | No exposure |
| Selected active research | 959 | −1,948.75 | **−5,516.23** | −16.41 to −6.55 |
| First setups | 1,403 | −1,040.00 | −6,259.16 | −15.96 to −9.80 |
| Linear ranking only | 901 | −1,683.75 | −5,035.47 | −14.81 to −6.20 |
| Nonlinear ranking only | 902 | −1,486.25 | −4,841.69 | −14.32 to −5.82 |
| Follow or fade ranking only | 796 | +162.50 | −2,798.62 | −13.81 to +2.35 |
| Follow or fade with pullback | 381 | +820.00 | −597.32 | −8.00 to +4.91 |

Across 484 scheduled days, 470 had some data. The active simulation traded on 434. There were 50 zero-trade days, 108 with one, 127 with two and 199 with three. Of 959 signals, 491 came outside 09:30–16:00 Eastern. The model bought 722 times and sold short 237 times. It traded against the chart setup 743 times. The median hold was 28 minutes 49 seconds. There were 553 stop exits, 403 time exits and three exits on data gaps. Its win rate was 32.4% and the peak-to-trough loss at daily closes reached $6,195.23. The worst trade lost $74.97. Both the cash-hours and overnight subsets lost money.

The loss preceded fees. Even an assumption of frictionless trades would leave the same 959 fills down $1,948.75. The model forecast a combined loss of $3,083.94 after costs. The most favorable forecast across the three fitted policies was still −$0.71. Forcing the desired frequency did not supply a profitable direction. The pullback experiment is a candidate for further testing on stronger data, and the uncertainty interval still includes losses.

| Year | Active research trades | Net USD |
| --- | ---: | ---: |
| 2022 | 670 | −2,726.15 |
| 2023 | 458 | −1,146.26 |
| 2024 | 531 | −1,511.57 |
| 2025 | 495 | −2,612.65 |
| 2026 through Dec 11 | 464 | −2,903.58 |

The above spans development, selection and evaluation. The combined $10,900.21 loss across 2,618 fills is descriptive. The untrained first-setup benchmark spans the full 2020–26 sample and lost $21,082.58 on 4,914 fills. Results from overlapping simulations must not be added together. Intervals use 10,000 whole-month bootstrap draws with seed 27031, including inactive dates. They are exploratory and unadjusted for multiple comparisons.

## Data and execution checks

[Source audit](m2-tape.md) · [Calendar](../artifacts/model2/calendar.csv) · [Quote study](m2-quotes.md) · [Monitor parity](../artifacts/model2/parity.json)

We retained 45,276,157 in-session observations across 1,733 scheduled dates, with no records on 65 dates and partial coverage on others. The first available data start January 27, 2020. Observations are usually three seconds apart. The one-second clock cannot recover missing ticks. For each final portfolio a separate second-by-second replay traversed 40,075,200 clock seconds including idle time and the pause, reproducing 18,458 forecasts and every simulated trade exactly. This checks code consistency. It cannot validate the source prices.

The $3.72 turn comprises one adverse tick per fill and an assumed $1.22 round-trip fee. Verify applicable [IBKR Canada commissions](https://www.interactivebrokers.ca/en/pricing/commissions-futures.php) and [exchange charges](https://www.interactivebrokers.ca/en/accounts/fees/CME.php) separately. Another tick per fill reduced active net to −$7,846.26. Doubling latency reduced the loss slightly to $5,488.70. Each test reapplies risk controls. Margin, tax, financing, CAD conversion and actual broker execution are outside the model.

An 11-day daytime check used 10,006,708 [ES trade records](m2-quotes.md) from May 1–15, 2026. Both feeds started fresh at 07:00 Eastern for this check. Using the original archive produced 197 setups, 17 active trades and +$10.51. Using the last reported ES print in each occupied second with the latest available earlier peer data produced 193 setups, 12 active trades and +$16.61. Neither strict rule replay traded. A separate check held the full-session entries and exits fixed. Only 11 of 22 active trades had matched quote observations. Those 11 changed from +$20.33 to +$42.83. The secondary data lack a verified contract, quote provenance and explicit time zone. The result cannot resolve the multi-year loss.

The next useful experiment requires synchronized, dated ES and MES trades and quotes, ideally including order-book updates. That would test whether an apparent rejection is accompanied by actual aggressive buying or selling, what the executable spread was and whether a delayed fill was possible. No account was accessed and no subscription was purchased.
