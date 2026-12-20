# V18 · Did the one-second recovery repeat?

**No. The ten-minute hold lost money and underperformed the early exit on both additional ES samples, under both execution assumptions.** The March–April pilot had survived the nonoverlap check. These two archives show why that result alone is weak evidence for changing a stop.

[Plan](m18-plan.md) · [Original pilot](m18-hold.md) · [Source coverage](../artifacts/model18/ticks.json) · [Derived visits](../artifacts/model18/repeat.csv.gz) · [Totals](../artifacts/model18/repeat.json)

## Primary comparison

Repeat the [V15 detector](m15-cadence.md) from the start of each available session and take the first unresolved visit to each eligible swing. No forecasts or fitted filters enter this test. Keep the same incoming direction on both paths. Take the earliest contact each day and reserve 600 seconds from it before considering another, breaking ties by ascending direction. Keep rolling the same rule without a trade-count limit. Closing early does not unlock an extra trade in this comparison.

The early alternative exits on the first observed crossing plus delay, capped by the common deadline. The fixed alternative waits until 600 seconds after contact with no protective stop. Use the first available mark and the same gap rules as the pilot. One MES-equivalent contract earns $5 per point from ES transaction marks. Ordinary execution uses a six-second delay and $3.72 cost. Stress uses twelve seconds and $6.22. An earlier crossing during a committed entry still incurs costs. These are matched proposals with a common reservation, without a funded account or verified MES fills.

| Source and execution | Reserved visits | Early gross | Fixed gross | Early net | Fixed net | Fixed minus early | Fixed net excluding best two dates |
|---|---:|---:|---:|---:|---:|---:|---:|
| December 2023 ordinary | 20 | −$86.25 | −$153.75 | −$160.65 | −$228.15 | −$67.50 | −$213.39 |
| December 2023 stress | 20 | −$73.75 | −$130.00 | −$198.15 | −$254.40 | −$56.25 | −$227.14 |
| July 2026 ordinary | 111 | −$305.00 | −$671.25 | −$717.92 | −$1,084.17 | −$366.25 | −$1,216.11 |
| July 2026 stress | 111 | −$247.50 | −$597.50 | −$937.92 | −$1,287.92 | −$350.00 | −$1,306.11 |

The plan required a positive fixed net and an improvement over early settlement in each sample at both delays. Both conditions failed in every row. The last column excludes the two highest net dates for that path, even if a high-ranked date still lost money.

## Where the disagreement with the pilot arose

| Sample | First favorable crossing, count | Effect of continuing | First adverse crossing, count | Effect of continuing | Deadline, count |
|---|---:|---:|---:|---:|---:|
| December ordinary | 4 | −$17.50 | 11 | −$50.00 | 5 |
| December stress | 4 | −$8.75 | 11 | −$47.50 | 5 |
| July ordinary | 19 | −$387.50 | 61 | +$21.25 | 31 |
| July stress | 18 | −$371.25 | 61 | +$21.25 | 32 |

The deadline contributes zero to the difference. Under stress one July crossing order could no longer arrive before the deadline. In December the early adverse exit saved money compared with holding. In July the modest improvement after adverse crossings was overwhelmed by giving back gains on favorable crossings. These categories explain realized results. They are unknown at entry.

All ordinary and stressed paths had known settlements. No December path required a gap exit. Of July's 111 reserved visits, two early and six fixed exits used the first usable mark after a disruption in each scenario. The secondary comparison retains all visits, including overlapping ones. On all 21 December contacts, fixed net was −$195.62 ordinary and −$229.37 stressed, respectively $10.00 and $1.25 worse than early. On all 117 July contacts, fixed net was −$1,112.74 and −$1,330.24, respectively $382.50 and $367.50 worse.

## What the repeat can establish

The [additional samples](m3-sources.md) contain ES transactions. In the December 1–8, 2023 ES.n.0 TBBO archive, group by the provider's receipt second. Exclude December 7–8 under the existing quarterly roll rule. In the July 1–17, 2026 ES archive use the available event clock. July 3 was outside the established full-session calendar. Keep partial coverage. In both cases take the final qualifying print in each completed UTC second and omit seconds with a locked or crossed quote. Never interpolate a missing second. Session seconds begin at 18:00 Eastern on the preceding evening. Omit the settlement boundary at second 82,800.

| Sample | Included session dates | Usable marks | Gaps over ten seconds | First visits | Reserved |
|---|---:|---:|---:|---:|---:|
| December 2023 | 4 | 148,239 | 2,961 | 21 | 20 |
| July 2026 | 12 | 623,175 | 2,694 | 117 | 111 |

Both samples passed the original V15 completed-minute quality check on every accepted contact. A missing second can indicate a quiet market or an absent record. The July archive does not establish the expiry or receipt latency. A source clock check cannot certify executable quotes. Prior studies had inspected these markets and dates, although they lie outside the March–April one-second pilot. Four and twelve dates cannot separate market regime from sampling differences. The evidence rejects a repeat of this particular pilot improvement under the stated test. It does not establish that every adverse crossing should trigger an exit.

## Reproduction

Run `python -m tools.m18_repeat` against the released evidence. It checks the source calendar, paired delays, first crossings, clocks, price arithmetic, reservation and totals. Run `python -m unittest tests.test_m18_repeat` for controlled cases. With the private tick matrices, corresponding minute context and research dependencies, `python -m tools.m18_repeat --rebuild` reruns detection. The [driver](../tools/m18_repeat.py) calls the same visit builder and initial-visit filter used by V15. The compact table expresses entry, exit and trigger marks as quarter-point offsets from the visit. The arrival offset is visit minus pivot. Replaying this same extraction on the original one-second pilot reproduced all 83 contacts and both sets of delayed ES outcomes.
