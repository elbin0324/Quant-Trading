# V15 · How much of the reaction could an order capture?

**Following the arriving move at contact earned $0.10 gross per visit against a $3.72 round trip.** Following the confirmed reaction lost $0.38 gross per completed trade. The apparent $14.43 move into confirmation uses a direction that the crossing itself reveals. An earlier order would need a way to choose that direction in advance.

[Visit records](../artifacts/model15/timing.csv.gz) · [Paired estimates and intervals](../artifacts/model15/timing.json) · [Study plan](m15-plan.md) · [Predicting the first crossing](m15-learn-plan.md)

## Start the clock before knowing the outcome

On the sampled ES history from 2021 through December 11, 2026, the [detector](m13-signal.md) found 30,364 eligible first visits and 10,491 eligible retests. Each visit must pass the data checks with at least 30 minutes 45 seconds left in the session segment. A retest also requires a usable, already observed break and a fresh return. Its clock starts at that return.

| Visit | Eligible at arrival | Confirmed | No crossing before interruption or segment end | Crossed too late | Failed quality at crossing |
|---|---:|---:|---:|---:|---:|
| First | 30,364 | 30,193 | 108 | 60 | 3 |
| Retest | 10,491 | 10,425 | 39 | 27 | 0 |
| Total | 40,855 | 40,618 | 147 | 87 | 3 |

All 40,618 confirmations match the V14 records. Restricting an early trade to those rows would use future information. We keep the other 237 visits. A later confirmation can still arrive too late for a ten-minute trade.

## How waiting changed the return

All strategies below share a deadline 600 seconds after the visit. They use the first sampled price at or after that deadline on a continuous tape. There is no protective stop. Each entry waits at least six seconds. One hypothetical MES earns $5 per ES point before costs. A wait strategy earns zero if a usable confirmation and delayed fill do not both arrive before the deadline. Skips and canceled entries cost nothing.

Following the arrival means buying an approach from below and selling an approach from above. A retest approaches from the other side. Following the reaction means buying an upward confirmation and selling a downward one. The rows that wait and retain the original side isolate the timing change. Choosing the reaction at the same later entries measures the additional effect of changing direction.

| Policy per known visit | Gross USD | Net USD, 95% interval | Recent net | Stress net |
|---|---:|---:|---:|---:|
| Enter on arrival, follow | +0.10 | −3.62 [−3.84, −3.41] | −3.77 | −6.08 |
| Enter on arrival, fade | −0.10 | −3.82 [−4.03, −3.60] | −3.67 | −6.36 |
| Wait, follow arrival | +0.10 | −2.90 [−3.09, −2.70] | −2.93 | −4.91 |
| Wait, fade arrival | −0.10 | −3.09 [−3.29, −2.90] | −3.09 | −5.07 |
| Wait, follow reaction | −0.31 | −3.30 [−3.56, −3.04] | −3.35 | −5.23 |
| Wait, fade reaction | +0.31 | −2.69 [−2.95, −2.43] | −2.67 | −4.75 |

The ordinary comparison includes 40,854 visits. One exit on January 19, 2024 was unpriceable and is omitted across policies. Six orders at arrival canceled before entry. The wait policies completed 32,888 trades. Relative to entering on arrival and following, waiting for the reaction and following it saved **$0.725 in fees** per visit [+$0.707, +$0.742] and reduced gross by **$0.403** [−$0.730, −$0.078]. The net difference was +$0.322 [−$0.011, +$0.646]. At the same waiting entries, switching from the arrival direction to the reaction direction cost $0.404 per visit [−$0.712, −$0.107].

Recent means 14,976 visits from 2025 onward. Stress uses twelve seconds of delay and $6.22 per round trip over the full period. Stress had seven cancellations, one unpriced exit and 32,785 completed waiting trades. These opportunities can overlap. An account holding one position at a time cannot collect all their returns.

## Where the $14.43 comes from

For each of the 32,888 ordinary waiting trades, orient price changes by the direction of the eventual confirmation. The first observed crossing of a barrier determines that direction. Even a fair random walk will show a favorable move into the barrier when viewed this way. The first two amounts below occur before a waiting trade has any exposure.

| Portion of the path | Mean per completed waiting trade | 95% interval |
|---|---:|---:|
| Visit to confirmation, measured in hindsight | +$14.43 | +$13.49 to +$15.47 |
| Confirmation to delayed fill | −$0.21 | −$0.26 to −$0.16 |
| Fill to exit, gross | −$0.38 | −$0.70 to −$0.06 |
| Fill to exit, net of $3.72 | −$4.10 | −$4.42 to −$3.78 |

Price pulled back by $0.21 on average during the delay, improving a follower's entry price. The average wait for confirmation was 190 seconds. About 404 seconds remained after filling. For 2025 onward the corresponding move into confirmation was +$16.56 and the gross after filling was −$0.42 [−$1.06, +$0.27].

**What if the early order exits on the crossing?** In a separate comparison, enter on arrival and exit at the first raw crossing plus six seconds, capped at the same 600-second deadline. Use the deadline without a crossing. The order stays committed even if price crosses during entry delay. Following arrival averaged $0.00 gross [−$0.15, +$0.15] and lost $3.72 net per paired visit. Gross was +$0.16 [−$0.02, +$0.34] on first visits and −$0.47 [−$0.79, −$0.14] on retests. This changes the exit too. The [prediction study](m15-learn-plan.md) excludes 176 first visits that had already crossed on arrival and can use an early exit even when the later ten-minute mark is unknown.

## Does a longer clock change the picture?

As a descriptive follow-up, take every V14 confirmation and restart the original unprotected exit clock there. Exit after two hours or 30 seconds before segment end, whichever is earlier. Use the published [V14 paths](../artifacts/model14/offers.csv.gz) and follow the mechanical reaction regardless of the model's preference. This uses a different starting population and deadline from the paired timing study.

Of 40,618 confirmations, six entries canceled and 18 exits lacked prices. On 40,594 priced trades, including 499 gap exits, the average move into confirmation was +$15.01, followed by −$0.23 before filling. The remaining move averaged **−$0.77 gross** [−$1.60, +$0.03] and −$4.49 net. On 14,889 recent settlements gross averaged −$1.76 [−$3.35, −$0.18] and net averaged −$5.48. These calculations do not estimate the value of changing the deadline for an otherwise identical trade list.

## Execution and reproduction

* The [visit builder](../quant/m15_timing.py) freezes eligibility on each observed visit. The original contact is `s`, the current visit is `visit_s` and the first raw crossing is `trigger`. The latter may be blank, late or fail the minute-quality check. The prefix `n_` denotes ordinary execution and `z_` stress. The field `split` records the early exit price. It doubles as the waiting entry price only when `wait` equals one. The field `exit` is the common final price.
* On 228 visits the crossing happened at arrival. Among ordinary entries, 831 crossings had happened by the first fill. On 223 visits both early fills occurred on the same mark and incurred the full cost. Gaps before entry cancel. After entry the [execution rules](../quant/m12_execution.py) use the next usable mark when available, which can come after the deadline. The ordinary replay had 32 gap exits at the common horizon and 13 in the shorter comparison. The [alternate feed check](m15-feed.md) found earlier crossings inside complete minute bars for 4,211 of 20,468 testable first visits. The [sampling pilot](m15-cadence.md) varied observation frequency on the same stream. Sampled ES marks cannot establish the exact event order or executable MES prices.
* Intervals use 5,000 paired calendar-month resamples with seed 4017 and recompute pooled means per draw. They preserve within-month overlap. They omit repeated strategy search and uncertainty about the feed. The recent dates are part of the full sample.
* Run `python -m unittest tests.test_m15_timing` for the [controlled checks](../tests/test_m15_timing.py). Run `python -m tools.m15_timing` with the research dependencies to [recompute the estimates](../tools/m15_timing.py) from the public visit records and the V14 offers and calendar. Add `--rebuild --workers 2` to regenerate the visits from private `data/m2` and `data/m3bars`. The exported panel includes 2020 for fitting. Scoring begins in 2021.
