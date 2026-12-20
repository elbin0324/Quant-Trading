# How sensitive are the exits to the price clock?

**None of the V21 FULL entry approvals fell on the 36 dates with one-second data.** This leaves no direct check of those selections on the finer feeds. The [clock report](../artifacts/model21/clock.json) measures how often marks and exit paths disagree at the original contacts, including the ones declined by the model. All these dates have featured in earlier research.

[Plan](m21-plan.md) · [Path rules](m21-paths.md) · [Replay](../quant/m21_clock.py) · [Synthetic tests](../tests/test_m21_clock.py)

## How many contacts can be compared?

Use only date, source and observed second count from the [V20 session list](../artifacts/model20/sessions.csv). The slower [Thinkorswim archive](m2-tape.md) supplies the V21 contact times. For each contact at session second s, require the last trade in the exact interval [s − 1, s) from the finer series. Keep a missing observation missing. Session seconds begin at 18:00 Eastern the prior day and exclude the ending boundary at 82,800.

| Fine source | Dates | Dates with snapshots | ES seconds | V21 contacts | Matched at s | Different ES price at s |
|---|---:|---:|---:|---:|---:|---:|
| [December 2023](m18-ticks.md) | 4 | 1 | 148,239 | 36 | 30 | 17 |
| [March–April 2026](m3-sources.md) | 20 | 20 | 385,246 | 1,697 | 321 | 192 |
| [July 2026](m18-ticks.md) | 12 | 12 | 623,175 | 1,201 | 965 | 474 |
| Total | 36 | 33 | 1,156,660 | 2,934 | 1,316 | 683 |

The matches span 32 dates. Of the remaining 1,618 contacts, 385 fall outside the fine data's observed span for the day and 1,233 lack an exact second inside it. Missing seconds may reflect trading inactivity, filtering or a coverage failure. Across all 345,486 common timestamps, ES prices agree 183,616 times. December uses provider receipt times, March–April uses completed one-second trade bars, and July uses presumed event timestamps. Equal clock labels cannot establish simultaneous availability, contract identity or exchange order.

## What changes on the same decision?

Keep the original approach, second and planned risk distance. Replay long and short separately with each tape's own observed price at s. Use both the static and the deterministic trailing rules under each delay. No contact detection, forecast update, learned management or funded account enters this comparison. The selected-side subset uses just the original nonzero FULL side when present. These paths overlap and can share most of their observations.

* **Original** uses the recorded snapshot path.
* **Full** uses all retained ES one-second observations.
* **Thin** uses the same fine prices restricted to seconds also observed by the snapshot feed. This exposes the effect of sampling and any resulting interruptions while keeping the source constant.

The table counts directional paths. Each row starts with 2,632 possibilities from 1,316 contacts. A pair is usable only when both entries and both corresponding exits are priced and uninterrupted. No matched direction lacked a price in V21. All omitted pairs had an interruption. The signed difference in ticks is full minus the reference. The mean absolute difference includes unchanged pairs. One quarter-point tick is $1.25 per hypothetical MES. Costs cancel within each same-delay pair.

| Delay | Rule | Reference | Usable | Exit reason changed | Gross changed | Mean absolute ticks | Sum signed ticks |
|---|---|---|---:|---:|---:|---:|---:|
| 6 s | Static | Original | 2,181 | 106 | 1,601 | 2.80 | −302 |
| 6 s | Static | Thin | 1,445 | 30 | 811 | 1.92 | −67 |
| 6 s | Trail | Original | 2,193 | 181 | 1,659 | 3.21 | −249 |
| 6 s | Trail | Thin | 1,486 | 62 | 871 | 2.29 | −16 |
| 12 s | Static | Original | 2,182 | 90 | 1,554 | 2.82 | +23 |
| 12 s | Static | Thin | 1,425 | 30 | 816 | 1.89 | +118 |
| 12 s | Trail | Original | 2,197 | 169 | 1,620 | 3.19 | −162 |
| 12 s | Trail | Thin | 1,461 | 57 | 862 | 2.31 | +3 |

The usable populations differ. Restricting six-second static paths to the same 1,445 directions uninterrupted on all three tapes, absolute gross differences average 3.36 ticks comparing full to original, 1.92 comparing full to thin and 3.52 comparing thin to original. Both mark selection and observation frequency matter. Absolute differences do not add. Signed sums can cancel across opposite directions and cannot represent a portfolio.

The report also records the signed move from each tape's decision mark to its delayed entry mark. A positive move means a higher long entry or a lower short entry. On the 2,181 six-second static pairs versus original, this move changes 1,516 times and the first actionable +1R clock changes 820 times, including changes in whether it occurs. A clock discrepancy cannot identify adverse order flow.

## How much does using MES trade prices change the move?

The March–April pilot has a corresponding MES trade close at 335,521 of its 385,246 ES seconds. Hold both times fixed from the uninterrupted full ES path. Substitute the MES trade closes only when both exact endpoints are observed. This comparison cannot identify bid and ask, order priority or fills. The trigger still comes from ES.

| Delay | Rule | Clean full pilot paths out of 642 | Exact MES pairs | Gross changed | Sum signed ticks, MES minus ES |
|---|---|---:|---:|---:|---:|
| 6 s | Static | 614 | 544 | 338 | −54 |
| 6 s | Trail | 616 | 545 | 335 | −49 |
| 12 s | Static | 614 | 531 | 308 | −11 |
| 12 s | Trail | 615 | 531 | 299 | +27 |

## Reproduction

Use `python -m unittest tests.test_m21_clock` for synthetic marks. The private rebuild uses `python -m tools.m21_study --stage clock` after events, paths and scores are available. It needs the original matrices in `data/m2`, `data/m3_second`, `data/m18_ticks/tbbo` and `data/m18_ticks/july`. Keep all four directories private.

`quant.m21_clock.summarize(report)` recomputes denominators and changes from the released contact records. `verify(report, events, scores, paths)` also checks registration, original contact IDs and prices via the original paths, known outcomes and clock ordering. Reproducing the alternative tape prices requires the private inputs. The default ten-minute horizon belongs to V21. The separate thirty-minute experiment must pass `horizon=1800` to both `audit` and `verify` with its own paths and scores.
