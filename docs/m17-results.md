# V17 · What if we stop waiting for the first contact?

**The new architecture found more trades than the primary V16 model. Its apparent strength was concentrated in 2022.** The sector model made $1,723.34 on 278 fills that year. The other five years lost $2,085.91 in aggregate. No candidate met the return, uncertainty and participation requirements.

[Protocol](m17-plan.md) · [Account comparison](../artifacts/model18/report.html#results) · [Accounts](../artifacts/model17/accounts.json) · [Verification](m17-verify.md)

## How it trades

1. At each eligible half hour, record the last 45 minutes of ES activity. Measure approach, pressure, range and the way an earlier excursion resolved. Distinguish a hold, a failed break, a successful retest and no break. This creates 53,213 [eligible observations](m17-clock.md), including overnight, of which 14,566 are cash-hour observations.
2. Estimate the payoff common to both directions and the advantage of long over short using [mirrored ridge regressions](m17-learn.md) fit to earlier years. The preferred side must beat $3.72 in predicted gross dollars. The [breadth variant](m17-context.md) uses SPY, XLK, XLF, XLP, XLY, HYG and TLT over a 15-minute period ending a minute before the decision. It falls back to cash ES on 1,949 observations with missing or stale data.
3. Start from $30,000 and trade one simulated MES at sampled ES marks. Entry waits six seconds. A stop 4–20 points from the fill, set by the earlier 15-minute range, is monitored at every observation. A touched stop starts an irrevocable exit delay. Otherwise exit after 1,790 seconds from the decision. The stress simulation doubles latency and charges $6.22. The [path comparison](m17-paths.md) holds the proposal list fixed to isolate timing and costs.

| Independent account | Ordinary fills | Ordinary net | Stress net | Ordinary since 2025 |
|---|---:|---:|---:|---:|
| Momentum | 0 | $0 | $0 | $0 |
| ES structure, cash | 17 | −$1,051.99 | −$746.99 | −$663.39 |
| Structure with ETF breadth | 456 | −$362.57 | −$663.91 | −$315.08 |
| ES structure, all hours | 4 | −$22.38 | −$28.63 | −$97.41 |
| Combined cash and overnight | 459 | −$386.23 | −$692.57 | −$413.77 |

The 456 breadth fills generated $1,333.75 gross against $1,696.32 of costs. The mean gross was $2.92 per fill. The stop exits lost $9,583.25, while time exits earned $9,126.87 and gap exits $93.81. Interpreting the losses requires knowing how long the winners were exposed too. The early-exit question returns in [V18](m18-results.md).

## Attempts to disprove the explanation

* **Did ETFs supply useful direction?** On 14,565 priced cash observations, adding breadth increased directional mean squared error by 1.561 squared dollars. In 918 of 999 control runs that scrambled ETF signs by date and recomputed directional fits, error was no higher than with the actual signs. This is a [diagnostic](m17-stats.md) of weak directional evidence. It cannot prove there is no useful information in sectors.
* **Did we optimize the wrong loss?** The original risk-scaled loss penalized a given dollar error 25 times as heavily at a four-point stop as at a twenty-point stop. [Changing that objective](m17-weight.md) to squared dollars lost $1,735.05 ordinary and $2,291.30 stressed. All 42 original recent proposals were at the stop cap.
* **Did the gate suppress otherwise good trades?** A separate [2022–26 check](m17-pace.md) admitted additional trades based on earlier forecast percentiles. Ordinary fills grew from 380 to 969 and losses grew from $7.35 to $898.43. Only 329 of 1,231 dates had one to three trades. The expanded account did have a strong 2025, followed by a negative 2026. There was no trade count limit.

These diagnostics were specified after earlier results were known. There is no independent confirmation in a favorable slice of them.

## Later data check

The [December 18 archive](https://www.kaggle.com/datasets/brtnsmth/intraday-market-data/versions/373) was excluded from all fits and tested after the rules were fixed. December 14–16 were in the roll window. December 17 was absent. December 18 had 22,632 ES observations beginning late in the overnight session, with 30 eligible first visits and 35 eligible clocks. Ten of eleven cash clocks had ETF context. V17 placed no trades. The original V15 rule earned $81.28 and several wider variants earned $166.28 on **the same single event**. See [coverage](../artifacts/model17/week-source.json) and [results](../artifacts/model17/week.json). This week appeared in an earlier SPY post review and offers only an implementation check.
