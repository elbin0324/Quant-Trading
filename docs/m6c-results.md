# Model 6C · Did it take one to three trades a day?

**Yes for frequency. No for profitability.** The simulation took one to three trades on 419 of the last 484 scheduled full sessions, with no more than three on any date. The $30,000 account lost $4,368.79 after costs. Trading remains disabled.

[Inspect each date](../artifacts/model6c/report.html) · [Predeclared participation test](m6c-plan.md) · [Reproduce and verify](m6c-run.md) · [Original joint model](m6-joint-results.md)

## The daily distribution

Each number under 0, 1, 2 or 3 is a count of scheduled dates with that many completed trades. A calendar date here is the futures session's ending date in New York. An evening signal belongs to the next session. Zero dates count in the averages.

| Year | Days | 0 | 1 | 2 | 3 | Trades | Trades/day | Days with 1–3 | Net USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 251 | 37 | 35 | 85 | 94 | 487 | 1.94 | 85.3% | −$1,931.64 |
| 2022 | 250 | 23 | 37 | 95 | 95 | 512 | 2.05 | 90.8% | −$1,342.14 |
| 2023 | 248 | 31 | 41 | 80 | 96 | 489 | 1.97 | 87.5% | −$1,910.33 |
| 2024 | 249 | 24 | 34 | 98 | 93 | 509 | 2.04 | 90.4% | −$1,520.98 |
| 2025 | 247 | 30 | 38 | 89 | 90 | 486 | 1.97 | 87.9% | −$2,521.67 |
| 2026 through Dec 11 | 237 | 35 | 29 | 77 | 96 | 471 | 1.99 | 85.2% | −$1,847.12 |
| **2025–26** | **484** | **65** | **67** | **166** | **186** | **957** | **1.98** | **86.6%** | **−$4,368.79** |

I set an additional minimum of 80% of scheduled dates with one to three fills in **each year**. Averages can hide long stretches of inactivity. Every year met that criterion. In the least active 60-session stretch of 2025–26, the account traded on 45 dates. The full study had 2,954 trades on 1,302 of 1,482 dates. Each of the three periods started at $30,000. Combining their results would require decisions about capital replenishment and the account suspension rule.

**Why did it skip 65 days in 2025–26?** The roll exclusion removed 37 dates, 14 had no file and one had no usable opportunity. Another 13 had triggers but no entry. That leaves 419 active days out of 432 with offers. On the dashboard, select the zero bar and choose a date for details.

## How the model chooses an entry

Model 6B could stay in cash because every estimated payoff fell below zero after costs. The new experiment asks whether a model targeting the user's preferred pace can rank opportunities effectively. I changed the training target to gross profit per unit of planned risk. The ranking can take signals whose expected move falls short of the trading expense. This deliberate choice makes 6C a **simulation of participation**.

The [shared fit](m6-joint-fit.md) uses the level, earlier visits, candle shape, sampled volume, volatility, other markets and available projected options concentrations. It adds what happened between contact and trigger. All six setups compete for one account and keep their [plan-specific exits](m6-exit.md). A unit of risk equals the initial maximum stop distance times $5 per point. The realized loss can be larger.

Every January, fit on data before the preceding October. Use the intervening quarter only to initialize thresholds with the same fitted weights. Within each window, the score must beat zero and the 25th percentile of the best scores from up to 63 earlier dates with opportunities. Require at least 20 earlier observations. Keep thresholds fixed for the day. The first feasible signal above its threshold can take that window. Only simultaneous triggers compete directly. Never fill an empty slot to meet a quota.

| Window in Eastern time, by trigger | 2025–26 trades | Net USD |
| --- | ---: | ---: |
| 18:00 to 09:30 | 326 | −$1,447.72 |
| 09:30 to 12:30 | 312 | −$954.39 |
| 12:30 to 17:00 | 319 | −$1,966.68 |

The windows limit entries to one each. An outstanding position and its five-minute cooldown can block an otherwise eligible setup in the next window. Every new setup must have a fresh contact. The system also enforces the [session, warmup, risk and closing rules](m6-plan.md). Closures and interruptions restrict participation near some boundaries. Median holding time was 8 minutes 22 seconds.

## Why the financial test failed

The model lost $808.75 **before** modeled costs. The $3.72 round trip added $3,560.04 of expenses. Ending equity was $25,631.21 and maximum closed-trade drawdown was $4,726.83. The 95% interval for net dollars per scheduled day was −$11.76 to −$6.17 using 5,000 whole-month resamples. Earlier studies examined these dates, so none of these results is independent forward evidence.

| 2025–26 scenario | Trades | Net |
| --- | ---: | ---: |
| Ordinary six-second entries, three-second barrier exits | 957 | −$4,368.79 |
| Expense raised to $6.22 | 957 | −$6,761.29 |
| Entry and barrier delays doubled | 957 | −$4,271.29 |
| Both changes | 957 | −$6,663.79 |

Only **4 of the 957 selected trades** had a gross forecast above $3.72. A separate replay requiring the forecast to cover that expense at the time of entry closed **37 trades**, losing $131.39. This number is larger than four because, after skipping a weak early entry, the account can still take a stronger opportunity later in the window. Neither simulation met both objectives.

As a check, 32 deterministic random rankings used the same windows, entry plans, historical cutoff calculation and account rules. They averaged 967.7 trades and lost $3,829.49. The learned ranking fell behind by $539.31. The paired 95% interval for daily improvement was −$4.08 to +$1.92. The comparison controls for the broad clock and capacity, without matching every entry or plan. There is no clear evidence the ranking added value.

## What happens at one second?

The primary [ES archive](m2-tape.md) has irregular observations about three seconds apart. The simulation acts between minute closes. MES equivalents use ES marks at $5 per point. Bid and ask queues, intervening ticks, futures margin, taxes, currency conversion and real fills remain unobserved. The 2019 minutes provide context and 2020 supplies the initial fit. No equivalent 2018–19 tape was available.

In a separate check I used the existing 2026 model and earlier thresholds on one-second ES transactions from March 9 to April 16. The archive covers only 22 partial dates across 28 full scheduled sessions. After exclusions, 19 dates had contacts and seven produced a trade. Those seven lost $96.04. Only six positions had MES marks on both exact seconds. The six lost $4.82 at ES marks and $7.32 at MES marks. The unmatched position accounts for most of the seven-trade loss. Data is too sparse to infer full-session frequency, let alone actual execution quality. These dates overlap the main study.
