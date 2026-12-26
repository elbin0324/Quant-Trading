# Model 7 · What remains after a six-second entry delay?

When Nasdaq and Russell futures moved together while ES stood still, ES moved **0.069 points** in their direction before a simulated order could enter. From entry to the one-minute mark it moved another **0.001 points** on average. One MES needs **0.744 points** to cover the assumed $3.72 round trip. Even crediting the entire move from the decision would have covered less than a tenth of that expense.

The [diagnostic](../tools/m7_micro.py) uses only 2020–23. It samples one decision per minute independently of the [Model 7 reaction detector and account](m7-plan.md). Many paths overlap. Each mean describes one hypothetical opportunity, and the dollar results cannot be added up as an account return.

## How long does it take to see enough movement?

Suppose every measured window gets a long or short position. Let M be the average absolute move in points. Let q be the share of total absolute movement for which the predicted direction was correct. Then gross dollars per trade equal 5 × M × (2q − 1). Break-even requires q = ½ + cost / (10 × M). A correctly signed ten-point move counts ten times as much as a correctly signed one-point move. A flat move still incurs costs.

| Exit | Mean absolute points after entry | Required share at $3.72 | At $6.22 |
| --- | ---: | ---: | ---: |
| 12 seconds after decision | 0.419 | Impossible | Impossible |
| 60 seconds after decision | 1.153 | 82.27% | Impossible |
| 10 minutes after decision | 3.834 | 59.70% | 66.22% |
| 90 minutes after decision | 11.334 | 53.28% | 55.49% |
| Model 7 barriers and deadline | 9.559 | 53.89% | 56.51% |

“Impossible” means even perfect direction could not cover the stated cost across **all** those windows. Selecting a subset changes the denominator and could change the conclusion. The higher cost column holds every clock and price fixed.

## Which readings carried through?

Each value is the average ES move in the indicated direction, before costs, in points. The first move occurs while the order is waiting. The next three start at the delayed entry and end at a fixed time from the decision. The final column uses [Model 7 exits](m7-exits.md), with its own coverage. Counts give fixed-clock windows followed by resolved barrier paths.

| Direction | Counts | Before entry | To 60 sec | To 10 min | To 90 min | Barriers and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fade the last ES change | 152,627 / 154,734 | +0.026 | −0.009 | −0.020 | −0.089 | −0.057 [−0.130, +0.014] |
| Follow NQ and RTY when ES is flat | 23,802 / 24,218 | +0.069 | +0.001 | +0.041 | −0.005 | +0.003 [−0.119, +0.125] |
| Follow the past minute in ES | 228,990 / 232,603 | −0.015 | +0.009 | −0.030 | +0.029 | +0.020 [−0.018, +0.059] |
| Follow the past 30 minutes in ES | 246,545 / 249,693 | −0.006 | +0.003 | +0.035 | +0.294 | +0.140 [+0.005, +0.281] |
| Follow the five-minute peer gap | 243,609 / 247,497 | +0.004 | +0.009 | +0.066 | +0.130 | +0.064 [−0.016, +0.148] |
| Follow the minute in ES on a volume surge | 12,604 / 12,820 | −0.015 | +0.032 | −0.069 | +0.377 | +0.084 [−0.068, +0.244] |
| Follow NQ signed volume | 249,157 / 253,102 | −0.005 | +0.011 | −0.007 | −0.001 | +0.015 [−0.043, +0.075] |

Following the 30-minute trend with barriers averaged **$0.70 gross and −$3.02 net**. Its gross point estimate was negative in 2020 and positive in the three later years. The average 90-minute move after a volume surge was +0.377 points, with a 95% interval of +0.064 to +0.694. Even at the upper endpoint it fell short of ordinary costs.

**Do the exits matter?** On the same 246,545 trend decisions with both outcomes, the barrier rule earned 0.157 points less than the fixed 90-minute exit on average. The 95% interval for the difference was −0.310 to −0.013. On the same 12,604 volume surges the difference was −0.296 [−0.545, −0.043]. This comparison includes a small shift in the deadline because the barrier clock starts at entry. The longer, unprotected path also permits larger losses.

An exploratory split by clock illustrates the risk of selecting a rule on historical averages. From 09:31 through 10:00, the trend averaged +0.839 points to the 90-minute mark. Its interval spanned −0.109 to +1.820 and the 2023 mean was negative. With barriers it averaged just +0.024 points. The split supplies no basis for trading the open in isolation.

## Measurement and limits

* Use the first recorded [ES snapshot](m2-tape.md) at or after second two of each minute from 09:31 through 14:29 Eastern, allowing up to ten seconds of additional delay. Apply the [past-only feed checks](m5-quality.md). The 1,000 scheduled full dates include 80 excluded roll dates and 43 other dates without a file. There were 254,709 eligible decisions across 866 dates.
* Compare the most recent two snapshots for the fade and flat-ES rules. Both NQ and RTY must move in the same direction for the latter. For longer changes use the last snapshot at or before the lookback boundary in the current uninterrupted segment. The five-minute peer gap equals the average return of NQ and RTY minus the ES return, requiring both peers to have moved. Ignore zero or unavailable directions.
* A surge means the last completed [ES minute volume](m3-volume.md) exceeds twice the mean of the preceding 15 minutes. The [NQ volume split](m4-data.md) uses buys minus sells in the last completed minute. Require its close to be within ten NQ points of the last snapshot strictly before that minute ended and at most six seconds old. These feeds lack verified publication timestamps. NQ classification can be incomplete and asynchronous sampling may create apparent leads.
* Enter at the first mark at least six seconds after the decision. For fixed exits use the first mark at or beyond the listed time. Keep 250,636 windows on 851 dates with complete paths through 90 minutes. This retrospective screen removes 4,073 windows and can favor quieter periods. No such screen decides eligibility for the separate barrier replay.
* Freeze barrier distance using the [regular-grid range estimate](../quant/m5_market.py) at the decision because there is no prior contact here. The portfolio freezes its estimate at contact. Use six times that range, limited to 6–20 points and rounded up to a tick. A breach waits three seconds for execution. The time limit is 90 minutes from **entry**. One decision lacked a usable estimate and 11 cancelled. All 254,697 remaining paths resolved, including 3,106 gap exits.
* Draw 5,000 samples of the 48 calendar months with replacement using seed 701. For each, divide the summed oriented moves by the corresponding count. The 2.5th and 97.5th percentiles preserve overlap within months. These exploratory intervals omit dependence across months and research selection. The source gives ES marks, with no assurance of executable MES quotes.

Run `python -m tools.m7_micro` from the project root with the research dependencies and private `data/m2`, `data/m3aux`, `data/m3bars` and `data/m4flow` matrices. It runs offline and prints aggregate JSON including annual estimates and matched differences in `paired_change`.
