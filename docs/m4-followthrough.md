# Model 4 · Does a confirmed reaction carry another minute’s range?

**The model learned when a move was likely. It showed no reliable improvement at picking the direction.** Of 33,810 complete events in 2025 through December 11, 2026, 14,950 continued first, 15,365 reversed first and 3,495 reached neither boundary in five minutes. Among the 30,315 that reached one, **49.32% continued**. Even the highest forecast group continued only 49.40% of the time among hits.

This [diagnostic](../tools/m4_followthrough.py) was specified after [portfolio selection](m4-selection.json) and before running this analysis. It makes no changes to the strategy. The archive has been studied before, so these are historical checks.

## Reading a reaction

Start with the [confirmed interaction](m4-touch.md). At resistance, a rejection points down after price reaches the reference and holds back below the band. A breakout points up after price holds above the far edge. A long retest requires a further move away, a return into the band and a fresh hold above. Reverse the signs at support. The study asks whether another move in that indicated direction comes **after** confirmation.

For example, suppose a rejection points down, the first ES observation at least six seconds later is 5,010.00 and the range estimate at contact was 1.12 points. Round that estimate up to 1.25 points, the next quarter-point tick. A sample at or below 5,008.75 first counts as continuation. A sample at or above 5,011.25 first counts as reversal. If neither appears in the next 300 seconds, including the endpoint, record neither. The delayed price anchors the label only. A move already captured by confirmation earns no credit.

## Which information helped?

The baseline uses 2020–24 outcome frequencies within each reaction type and time period, cash hours (09:30–16:00 Eastern) or outside. Add one count per outcome per group. The model uses the same six groups plus 29 measurements known at confirmation. These describe the level and earlier tests, approach and reaction, obstacle clearance, pressure, volume and recent candles. For example, extension measures distance beyond the band at confirmation. The 15-minute move compares that mark with a completed close. The range scale is frozen at contact using completed minutes.

Fit one multinomial logistic regression on 2020–24 with equal weight per event, training-only standardization and an L2 penalty (`C=0.01`). Freeze the fit and group frequencies for both test years. The script prints the difference between continuation and reversal coefficients, expressed in log odds per training standard deviation. Larger 15-minute moves in the indicated direction had a small positive coefficient (+0.016), while greater extension had a small negative one (−0.017). Near even odds those estimates each shift the fitted probability by about 0.4 percentage points with other inputs fixed. They describe training associations. They supply no evidence that waiting for any one signal causes a better outcome.

Mean negative log probability of the observed outcome measures forecast error. Lower is better. For direction alone, divide the predicted continuation probability by the sum of the two hit probabilities and score only events reaching a boundary. Whether a hit occurred was unknown at decision time.

| Test slice | Events | Neither | Continuation among hits | Three outcomes, baseline → model | Direction, baseline → model |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 33,810 | 3,495 | 49.32% | 0.95561 → 0.94006 | 0.69339 → 0.69366 |
| 2025 | 16,206 | 1,808 | 48.93% | 0.96586 → 0.94524 | 0.69325 → 0.69328 |
| 2026 through Dec 11 | 17,604 | 1,687 | 49.66% | 0.94618 → 0.93528 | 0.69352 → 0.69400 |
| Rejection | 17,181 | 1,846 | 49.34% | 0.96220 → 0.95048 | 0.69321 → 0.69377 |
| Breakout | 12,760 | 1,235 | 49.42% | 0.94525 → 0.92649 | 0.69352 → 0.69361 |
| Retest | 3,869 | 414 | 48.86% | 0.96054 → 0.93852 | 0.69379 → 0.69336 |

Three-outcome loss equals loss on hit versus neither plus the hit fraction times directional loss. The first term improved from 0.33390 to 0.31810, accounting for the overall gain. The paired 95% interval for the overall loss change was −0.01893 to −0.01209. For directional loss it was −0.00007 to +0.00064. An even coin has directional loss 0.69315.

## Could that forecast cover friction?

Split the directional scores at their training quintiles (47.84%, 48.74%, 49.48%, 50.27%). The forecast and observed percentages below cover hits only. Dollar averages include **every** complete event. Assign one rounded range at $5 per point for continuation, its negative for reversal and zero for neither. Forecast gross uses that range times the difference between the two unconditional hit probabilities, valued at $5 per point. Deduct $3.72 per event for the [modeled round trip](m4-data.md).

| Forecast group | Events | Predicted | Observed | Forecast gross | Observed gross | After cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lowest | 6,443 | 46.91% | 49.77% | −$0.34 | +$0.11 | −$3.61 |
| 2 | 6,629 | 48.32% | 48.95% | −$0.23 | −$0.19 | −$3.91 |
| 3 | 6,490 | 49.12% | 49.54% | −$0.14 | −$0.16 | −$3.88 |
| 4 | 6,564 | 49.86% | 48.91% | −$0.02 | −$0.19 | −$3.91 |
| Highest | 7,684 | 51.17% | 49.40% | +$0.33 | −$0.21 | −$3.93 |
| All | 33,810 | 49.16% | 49.32% | −$0.07 | −$0.13 | −$3.85 |

Wider boundaries carry more dollars. Let W be the sum of rounded widths over hits in points and N the number of complete events. The fraction of W contributed by continuations must exceed `0.5 + 3.72 × N / (2 × 5 × W)` to cover costs. It was **49.28% against 70.61% required** overall and 49.23% against 63.77% in the highest group. The 95% interval for mean gross dollars per event was −$0.24 to −$0.02 overall and −$0.55 to +$0.15 in the highest group.

This arithmetic assumes exact barrier values and assigns zero change to timeouts. Actual trades could exit elsewhere. Sampled ES marks can miss moves between observations. They cannot establish MES fills or queue priority. Nearby events can share price paths and overlap positions. These amounts cannot be added up as portfolio returns.

## Coverage and reproduction

The [main replay](../quant/m4_replay.py) saves confirmed events with at least one feasible exit plan. Use one row per saved decision, regardless of plan outcomes or account eligibility. Discard any window lacking continuous coverage from confirmation through the first sample at or beyond the deadline, even after an early hit. The [replay gap checks](../quant/m4_exits.py) cover breaks in observation, price jumps and stale marks. No label crosses a session segment. This complete-window restriction can bias the sample.

| Period | Sessions with data | Confirmations | Saved | Incomplete | Used |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2020–24 | 1,198 | 72,294 | 71,802 | 101 | 71,701 |
| 2025–26 | 470 | 34,412 | 33,849 | 39 | 33,810 |

Intervals use 5,000 paired resamples of the 24 test calendar months with replacement, seed 411, retaining all events in each drawn month. They preserve overlap within months but omit dependence across months, fitting uncertainty and earlier research choices. With research dependencies, private ES snapshots and both main event caches in place, run `python -m tools.m4_followthrough` from the repository root to print the results as JSON.
