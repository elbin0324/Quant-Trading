# V23 · Could the other feed see the same setup?

**Only 35 of 65 signals on the short comparison dates have both required ES marks. Of those 35, the finer feed confirms both the sweep threshold and the prescribed response on 26.** Even among the 35, only three have exact MES trade closes at both ends of the six-second trailing path.

[Study plan](m23-plan.md) · [Clock evidence](../artifacts/model23/clock.json) · [Cross-check](../quant/m23_clock.py) · [Tests](../tests/test_m23_clock.py)

## Match the original observations

Retain all 36 partial dates in the [existing clock study](m21-clock.md). The original snapshots supply the level, risk, threshold B, first sweep time, response time and prescribed side. Compare each snapshot at second s to the ES trade close in the interval [s − 1, s). Keep missing observations missing. The two stamps may refer to different effective market times.

Check whether the alternative mark at the original sweep second also lies at least B ticks outward from the frozen boundary. At the response second, classify the alternative mark using the same boundary and threshold. Inside the buffer the rule would abstain. The first decision column below counts every exact response mark, independently of the sweep test. The last two columns require both observations and a corroborated sweep.

| Original group | Signals | Both times observed | Same decision | Sweep also reaches B | Sweep and side both agree |
|---|---:|---:|---:|---:|---:|
| All | 65 | 35 | 33 | 27 | 26 |
| Pre-open range | 41 | 20 | 20 | 15 | 15 |
| Opening range | 24 | 15 | 13 | 12 | 11 |
| Follow the break | 45 | 29 | 27 | 23 | 22 |
| Fade the break | 20 | 6 | 6 | 4 | 4 |

The groupings overlap. Eleven response times are outside the corresponding recording and 19 are absent inside its span. Sweep and response times happen to be present together in this sample. The code checks each independently. The alternative decision mark differs in price on 23 of 35 observations. Two classifications become neutral and none reverses. No signal approved by the additional model falls on these dates.

This checks a specific hurdle at two timestamps. It cannot establish the first crossing on the finer series, a continuous watch between the marks or agreement on the independently observed range high or low.

## Hold the decision fixed

Keep the prescribed side on every original signal with an exact response mark, including any conflicting alternative classifications. The following comparisons use the original 30-minute deadline. The full one-second marks determine entries, triggers and delayed exits on that tape. Compare against the original snapshot series and against those same one-second prices thinned to snapshot times. The table counts only uninterrupted priced pairs. It includes unchanged pairs when computing mean absolute differences. Positive signed ticks favor the full one-second result.

| Delay | Rule | Reference | Usable pairs | Gross changed | Trigger time changed | Mean absolute ticks | Sum signed ticks |
|---|---|---|---:|---:|---:|---:|---:|
| 6 s | Trail | Original | 35 | 33 | 32 | 5.51 | −15 |
| 6 s | Trail | Thinned | 35 | 27 | 27 | 2.83 | +13 |
| 12 s | Trail | Original | 35 | 32 | 33 | 6.00 | −90 |
| 12 s | Trail | Thinned | 35 | 25 | 28 | 3.83 | −34 |
| 6 s | Static | Original | 35 | 31 | 26 | 3.69 | +15 |
| 6 s | Static | Thinned | 34 | 22 | 19 | 2.76 | +62 |
| 12 s | Static | Original | 35 | 30 | 28 | 6.37 | +1 |
| 12 s | Static | Thinned | 34 | 23 | 22 | 3.09 | +73 |

One thinned static path at each delay had an interruption. No matched path was unpriced. For six-second trailing exits, the first actionable +1R time changes in 18 of 35 comparisons with the original observations. The actual exit time changes 34 times. These counts include a change in whether a trigger occurs.

Seven of the 35 matched signals come from the pilot with some paired MES observations. Only three provide both MES trade closes at the exact times of the full ES trailing path, at each delay. At six seconds the substituted gross move changes once, by +3 ticks in total. At twelve seconds it changes once, by −1 tick. The small sample cannot measure execution cost. No trade close guarantees an available bid or offer.

The 35 matched signals span 19 dates and may overlap. The comparisons exclude funding constraints. They do not update the account, simulate new approvals or establish achievable MES returns. For reproduction, run `python -m tools.m23_study clock` with the private source files and existing model tables. The released `clock.json` includes the prescribed directions, both-direction controls, model subset, timing evidence and alternative sweep checks. `python -m unittest tests.test_m23_clock` exercises missing seconds, threshold equality, contrary marks and unchanged original directions.
