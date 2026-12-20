# V23 · Did the market accept or reject the first break?

The [V23 detector](../quant/m23_events.py) freezes a pre-open and an opening range, then observes the first outward move through each extreme. The entry decision waits for a response. No movement before the delayed entry earns a simulated return.

[Study design](m23-plan.md) · [Decision rows](../artifacts/model23/events.csv.gz) · [Daily coverage and exclusions](../artifacts/model23/coverage.json) · [Tests](../tests/test_m23_events.py)

## Four watches per observed non-roll date

Use [ES snapshots](m2-tape.md) in Eastern wall time. The pre-open window includes 08:30 and ends just before 09:30. The opening window includes 09:30 and ends just before 10:00. Record the high and low inside each window. Require an observation within nine seconds of the start, one within nine seconds before the end and one within nine seconds at or after the end. All must belong to the same continuous segment. A gap over ten seconds, a jump over 0.5%, a freeze of at least 180 seconds or a scheduled pause starts a new segment.

Freeze the price levels and volatility at the first post-range snapshot. That snapshot can breach the range immediately. It cannot change either extreme. Use the preceding twenty complete one-minute ES true ranges, including the prior observed close. Discard the highest and lowest, average the remaining eighteen and floor at two ticks. Save this estimate A in fractional ticks. The band B is half A rounded upward, at least two ticks. The initial protection R is twice A rounded upward, at least twelve ticks. A tick is 0.25 ES point. A higher current range estimate later in the session cannot resize an existing watch.

Consume each high on its first observed price at least B ticks above it, each low on its first price at least B below. A jump qualifies at the recorded price. No intervening price or crossing time is inferred. At the first observation at least 60 seconds after the sweep, require a delay of at most 69 seconds, uninterrupted history and the [quality screen](m5-quality.md) at both sweep and response. The latest decision is 15:29:15, preserving 1,845 seconds before 16:00. A failed screen, late response or neutral mark consumes that watch.

| At the response | High sweep | Low sweep |
|---|---|---|
| At least B ticks beyond the same extreme | Buy | Sell |
| At least B ticks back across that extreme | Sell | Buy |
| Less than B ticks from the extreme | Abstain | Abstain |

When several non-neutral responses share a decision second, prefer the opening range and then the high. Record the number of losing candidates in `collision`. No watch can produce a second attempt. A full session has at most four opportunities before collisions, entry filters or funding.

For example, a pre-open high of 5,000 and B of two ticks triggers at 5,000.50. A response at 4,999.50 calls for a short. The favorable one-point change from sweep to decision is already over. In fact, every such reversal has moved at least twice B back from the first sweep mark by construction. Only the path after an actual simulated fill can test whether this side choice has value.

## Forecast inputs

The [decision file](../artifacts/model23/events.csv.gz) records seconds from 18:00 the preceding date. `freeze_s`, `sweep_s` and `s` identify the first post-range mark, first breach and decision. `d` is +1 for a high and −1 for a low. `rule` is the proposed long or short sign. `level_tick`, `high_tick`, `low_tick`, `sweep_mark`, `mark`, `band`, `atr_ticks` and `r` use ticks. `current_atr` is the decision-time ES range estimate in points used for [V22 context](m22-context.md).

The veto model receives 21 fields clipped to [−4, 4].

- Two indicators encode the opening range and the product of rule and outward signs, +1 for continuation and −1 for reversal.
- Range width enters as log₂ of width divided by A with a one-tick width floor. Initial breach depth and response distance use units of B. Risk enters as log₂ of R divided by twelve. Sweep age is the fraction of the time from range end to the decision cutoff that has elapsed at breach.
- The response candle runs from the breach mark through the decision. Orient prices by the rule side. Record signed change in units of A, lower minus upper wick divided by the candle range, and signed change divided by total absolute movement. Denominators have a one-tick floor.
- Both 30- and 90-minute windows include availability, signed drift, efficiency and range position. The volume terms are availability, price relative to lagged volume-weighted value and candle pressure over thirty released, matched minutes. Orient the directional terms by the proposed side. The two-second publication lag applies to external minute bars. Direct observations establish the frozen high and low.

## Reconciliation

| Stage | 2020 seed | 2021 through December 11, 2026 |
|---|---:|---:|
| Observed non-roll dates | 200 | 1,340 |
| Potential high and low watches | 800 | 5,360 |
| Usable frozen levels | 682 | 5,260 |
| First breaches | 499 | 3,851 |
| Timely responses passing quality | 497 | 3,847 |
| Neutral responses | 136 | 973 |
| Losing simultaneous candidates | 8 | 70 |
| Unique decisions | 353 | 2,804 |
| Follow / fade | 287 / 66 | 2,184 / 620 |
| Pre-open / opening | 200 / 153 | 1,625 / 1,179 |

Of 5,260 usable levels during evaluation, 1,373 never crossed by the cutoff and 36 watches ended at interruptions before any breach. Two sweeps failed quality. One later response failed quality and one was late. At every observed date, the terminal counts reconcile to four. Counts describe the completed session and never enter the entry forecast.

Independent private checks reconstructed all 3,157 range extremes, trimmed estimates, first sweeps and response clocks directly from the snapshots. Replaying each decision with the ES tape truncated there and unreleased bars removed reproduced all 5,534 compared rows across 1,458 dates, counting overlapping prefixes. Run `python -m unittest tests.test_m23_events` for synthetic checks including mirrored levels, ties, late decisions, interruptions, publication timing and the no-rearm rule.
