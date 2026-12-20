# V15 · Why 65.82% correct can lose money

On 24,228 first visits that reached either barrier within ten minutes, the learned model picked the first side **65.82%** of the time. Choosing the nearer barrier alone got **65.77%**. Using the model's more likely direction lost **$2.97 per resolved visit** after costs. Including timeouts and interruptions raised that loss to **$3.85**.

[Prespecified comparison](m15-learn-plan.md) · [Forecasts](../artifacts/model15/learn.csv.gz) · [Results](../artifacts/model15/learn.json) · [Account study](m15-results.md)

## What did it know at the visit?

The [timing panel](m15-timing.md) supplied 30,364 eligible first visits in 2021 through December 11, 2026. On 176, the barrier was already crossed at first contact. We set these aside before making predictions. The rest include 412 crossings at or before ordinary entry and 904 at or before stressed entry. Both simulations charge committed orders. Ordinary execution settled ten gaps and stress settled eleven. Every early position had a price.

At a high the incoming direction points up. At a low it points down. Measure the visit's signed position x from the pivot in that direction. Each barrier lies B points from the pivot. At x = −0.5 and B = 2, rejection needs only 1.5 points and continuation needs 2.5. A fair continuous walk with no deadline rejects 62.5% of the time by distance alone. A short at the high earns $7.50 on a rejection or loses $12.50 on a break before any delay or cost. Covering $3.72 requires more than 81.1% rejections in this example.

The geometric estimate of continuation is p₀ = (B + x)/(2B). A fractional logistic model learns an adjustment to its log odds using approach measurements, time and volatility. A first crossing within ten minutes earns a label of 1 for continuation or 0 for rejection. For an uninterrupted timeout use the observed deadline position scaled between the two barriers, clipped to [0, 1]. A forecast p therefore measures average progress, with partial credit at expiry. Its implied gross advantage for following the approach is 10B × (p − p₀) dollars at the idealized boundaries.

## Where did the money go?

The table takes the direction given by p above or below 0.5 on **every** open first visit. Correct refers to the barrier reached. Each price change uses a delayed ES entry and exit at $5 per point for one MES. Ordinary entry waits six seconds. Exit waits six seconds after the sampled crossing or uses the scheduled deadline, whichever comes first.

| Outcome observed later | Visits | Mean gross | Mean net |
|---|---:|---:|---:|
| Correct first side | 15,948 | +$10.79 | +$7.07 |
| Wrong first side | 8,280 | −$18.58 | −$22.30 |
| No crossing by deadline | 5,950 | −$3.74 | −$7.46 |
| Interrupted before a clear endpoint | 10 | +$3.75 | +$0.03 |
| All | 30,188 | −$0.13 | −$3.85 |

The first two rows select for a future crossing. Their Brier score was 0.223347 versus 0.223357 for distance alone. Accuracy improved by 0.052 percentage points with a 95% interval from −0.092 to +0.189 points. In 2025–26 the model scored 65.82% against 65.83%. On all 30,178 known bounded outcomes, including timeouts, squared error fell from 0.190699 to 0.190569. The change of −0.000130 had an interval of −0.000303 to +0.000041.

## Did a dollar target solve it?

The primary ridge model estimated actual gross dollars after delays. Its largest absolute estimate was $3.71084, so **zero** of the 30,188 forecasts cleared $3.72. This maximum describes one observation under the frozen penalty. It does not estimate the best attainable profit. The following comparisons take every preferred side before imposing a threshold or checking account constraints. A tie gets the expected result of a paid coin toss.

| Choice on identical opportunities | Ordinary gross | Ordinary net | Stressed net | Ordinary net 2025–26 |
|---|---:|---:|---:|---:|
| Always follow approach | +$0.16 | −$3.56 | −$6.00 | −$3.63 |
| More likely side from p | −$0.13 | −$3.85 | −$6.41 | −$3.83 |
| Follow when p exceeds p₀, otherwise fade | +$0.18 | −$3.54 | −$6.03 | −$3.44 |
| Direct dollar forecast's preferred side | +$0.25 | −$3.47 | −$5.95 | −$3.49 |

The direct side's gross interval was +$0.075 to +$0.430. Even its upper end falls well short of costs. From 2025 onward it averaged +$0.23 [−$0.03, +$0.48]. The ordinary mean squared error for predicting gross dollars was 280.753 for zero, 280.876 for direct forecasts and 281.975 for the converted bounded forecasts. Neither model clearly improved on zero.

To isolate the target, we also trained two linear regressions on identical rows with identical penalties. Only the response changed from movement to the bounded endpoint to movement between delayed fills. On 30,178 matched observations, direct minus bounded squared dollar error was −0.034 [−0.149, +0.076]. Changing the response alone showed little evidence of improvement.

## Why did the bounded forecast approve 529?

The conversion multiplies a probability difference by the distance between barriers. Median B was 10.50 points for approvals versus 2.25 across all open visits. Every approval followed the incoming move, and the direct model favored the same side on all 529. On 472 the bounded estimate still favored rejection by majority. The estimated payoff for a continuation outweighed its lower probability.

| Per approval before account limits | All 529 | 302 from 2025 |
|---|---:|---:|
| Predicted gross | +$6.12 | +$6.81 |
| Realized at bounded endpoint | +$5.75 | +$4.20 |
| Change to observed endpoint, including overshoot | −$0.34 | −$0.53 |
| Entry delay effect | −$0.48 | −$1.12 |
| Exit delay effect | −$0.40 | −$0.85 |
| Executable proxy gross | +$4.54 | +$1.70 |
| Ordinary net | +$0.82 | −$2.02 |
| Stressed net | −$1.87 | −$4.99 |

Values round independently. The ordinary net interval was −$2.92 to +$6.21 overall and −$5.51 to +$6.48 recently. The approvals fell on 203 dates and could overlap. These figures test which opportunities the model chose. Only a chronological account can measure how often it could act. On 79 of 381 approvals with sufficient [alternate prices](m15-feed.md), another archive showed an earlier barrier touch. The sampled order of crossings is uncertain.

## Reproduction

With the research dependencies and [timing table](../artifacts/model15/timing.csv.gz), run `python -m tools.m15_learn` and `python -m unittest tests.test_m15_learn`. The [learner](../quant/m15_learn.py) fits each January using 2020 and all later completed years before that January. The [study](../tools/m15_learn.py) checks that the three execution adjustments reconcile bounded and delayed dollars on every paired observation. The published `p_hit` is the fractional forecast, `direct_gross` and `hit_gross` are signed relative to the approach, and `direct_side` and `hit_side` are actual market directions after gating. A zero side means decline.

Intervals use 5,000 paired resamples of calendar months with seed 4017 and recomputed denominators. They hold forecasts fixed, omit uncertainty from model selection and use the same history as prior studies. Grouping majority payoffs by later outcome and describing barrier widths are follow-up explanations. No selection rule used those results.
