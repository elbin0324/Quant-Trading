# V22 · Thirty-minute paths on finer data

**The Market model selected no entries.** The [thirty-minute clock report](../artifacts/model22/clock.json) tests how the path labels change under the [registered design](m22-plan.md). An alternative path cannot demonstrate executable profit for this model.

The [source files, clock conventions and match rules](m21-clock.md) are unchanged from the ten-minute check. Of 2,934 original contacts on 36 partial dates, 1,316 have an ES trade close on the exact decision second. The feeds disagree about the decision price on 683. Reprice the two hypothetical directions at every matched contact with the original risk distance, giving 2,632 directional paths per delay and exit rule. The scheduled sale is now 1,800 seconds from the original contact. Keep gaps, stale periods and missing endpoints visible.

## Exit sensitivity

Compare the full one-second ES series with the original snapshots, then with the same one-second prices retained only at common snapshot times. Usable pairs require uninterrupted pricing on both sides of the comparison. In V22, the remaining matched paths were interrupted but conditionally priced. The mean absolute change is measured in quarter-point ticks across usable pairs, including unchanged pairs. Signed changes use full minus reference. Opposing paths can cancel and several paths can overlap. These totals cannot be read as account returns.

| Delay | Exit | Reference | Usable | Gross changed | Reason changed | Mean absolute ticks | Sum signed ticks |
|---|---|---|---:|---:|---:|---:|---:|
| 6 s | Trailing | Original | 2,120 | 1,665 | 149 | 4.01 | −477 |
| 6 s | Trailing | Thinned | 1,432 | 841 | 55 | 2.89 | −271 |
| 12 s | Trailing | Original | 2,127 | 1,663 | 149 | 4.07 | −259 |
| 12 s | Trailing | Thinned | 1,405 | 824 | 51 | 2.88 | −37 |
| 6 s | Static | Original | 2,063 | 1,572 | 86 | 3.54 | −274 |
| 6 s | Static | Thinned | 1,355 | 749 | 24 | 2.32 | +90 |
| 12 s | Static | Original | 2,066 | 1,548 | 68 | 3.50 | +295 |
| 12 s | Static | Thinned | 1,328 | 737 | 18 | 2.27 | +102 |

Restrict the six-second trailing comparison to 1,432 directions with uninterrupted observations on all three tapes. Full versus original changes the gross move 1,170 times and by 4.59 ticks on average in absolute terms. Full versus thinned changes the gross move 841 times and by 2.89 ticks on average. Thinned versus original changes the gross move 1,157 times and by 4.43 ticks on average. Source timing and sampling affect the result even on this common subset.

On the March–April pilot, 606 of 642 six-second trailing paths run uninterrupted using full ES observations. Both exact MES trade closes exist for 539 of those. Keeping ES entry and exit times fixed, 325 moves change with MES prices. The average absolute difference is 0.89 tick. At twelve seconds the figures are 609 uninterrupted, 532 paired and 302 changed, with a 0.75 tick average absolute difference. Trade closes cannot establish a bid, offer or fill.

## Coverage of the alternative model

A separate exploratory coverage count matches the [Core scores](../artifacts/model22/scores.csv.gz) with the report by date and second. Just six of its 619 nonzero directions lie on these dates. Two fall outside the recorded span and one lacks an exact fine second. The remaining three decision prices differ from the snapshots by three, one and three ticks. This small overlap limits any inference about Core on an alternative feed.

The [shared verifier](../quant/m21_clock.py) accepts `horizon=1800` for this report. Run `python -m tools.m22_study --stage clock` with the private tapes and completed study inputs to reproduce it. The released report contains both sides at every matched clock and the original Market selection, including abstentions.
