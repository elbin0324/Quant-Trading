# V18 · What happened after the first crossing?

**On this short one-second pilot, continuing to ten minutes earned $657.50 more than leaving at the first crossing under ordinary assumptions.** All the positive difference came from continuing through adverse first crossings. The gain survived removing overlapping opportunities. A much larger, slower-sampled archive showed only a few cents of improvement per visit.

[Follow-up plan](m18-plan.md) · [Paired clocks](../artifacts/model18/hold.csv.gz) · [Results](../artifacts/model18/hold.json) · [Original price comparison](m18-basis.md) · [Repeat on other dates](m18-repeat.md)

## Why investigate?

Across the 74 visits with exact ordinary ES and MES endpoints, the [basis comparison](m18-basis.md) found a total gain of $688.75 from ES movement. We chose this diagnostic after seeing that result. Keep all 83 original one-second ES contacts and trade the incoming direction. Price one MES at $5 per point using ES transaction marks and a round-trip cost of $3.72 with six seconds of delay or $6.22 with twelve.

The **early** path leaves after the first ES crossing of either frozen V15 barrier plus the same delay, capped at 600 seconds after contact. An order already committed still pays costs if it encounters the crossing before entry. The **fixed** path stays to 600 seconds without protection. The difference on each matched pair is $5 × arrival sign × (fixed exit − early exit). No entry choice or fitted prediction changes.

Both paths use the first available ES print at or after each scheduled time, with the [V15 continuity rules](m15-timing.md). There were no gaps forcing liquidation, cancellations or unresolved settlements. All 83 ordinary entries occurred exactly on time. Two stressed entries were a second late. At both delays, 75 fixed exits occurred on time and eight were one second late. This ES-only convention can price contacts without exact paired ES and MES prints.

## Which crossings explain the result?

| First exit instruction | Visits | Ordinary early net | Ordinary fixed net | Difference | Stressed difference |
|---|---:|---:|---:|---:|---:|
| Favorable crossing | 29 | +$617.12 | +$533.37 | −$83.75 | −$111.25 |
| Adverse crossing | 37 | −$860.14 | −$118.89 | +$741.25 | +$692.50 |
| Deadline | 17 | +$134.26 | +$134.26 | $0.00 | $0.00 |
| All | 83 | −$108.76 | +$548.74 | +$657.50 | +$581.25 |

A favorable or adverse label describes which boundary the path reached first. The delayed fill can have a different sign. The deadline group includes any event whose crossing order could not arrive strictly before the scheduled end. In the exported file, `kind` gives this distinction. The `time` settlement status means the scheduled early or fixed order completed on a continuous path. All these classifications use future observations for attribution. At contact we cannot identify the 37 adverse cases in advance.

## Did the result depend on exact endpoints or simultaneous trades?

| ES proxy, after costs | Visits | Early net | Fixed net | Fixed net excluding its best two dates |
|---|---:|---:|---:|---:|
| Ordinary, exact pairs | 74 | −$129.03 | +$413.47 | +$2.07 |
| Ordinary, other visits | 9 | +$20.27 | +$135.27 | −$61.04 |
| Ordinary, all | 83 | −$108.76 | +$548.74 | +$137.19 |
| Ordinary, earliest nonoverlapping | 72 | +$117.16 | +$789.66 | +$301.98 |
| Stress, exact pairs | 72 | +$13.41 | +$453.41 | +$61.89 |
| Stress, other visits | 11 | −$10.92 | +$130.33 | −$64.73 |
| Stress, all | 83 | +$2.49 | +$583.74 | +$40.94 |
| Stress, earliest nonoverlapping | 72 | +$123.41 | +$770.91 | +$224.42 |

Exact pairs require ES and MES prints at the two exact scheduled clocks. Membership changes with delay. The nonoverlap comparison starts afresh from **all** contacts on each date. Take the earliest eligible contact ordered by second then sign, reserve the whole ten minutes regardless of outcome, and repeat. The next contact can begin exactly at the previous deadline. The replay verifies that late releases cause no conflict. Eleven later contacts were skipped, regardless of the early exit time or the presence of MES marks.

The full ordinary fixed sum includes +$270.06 on March 9 and +$141.49 on April 8. Each row's last column omits its own two highest net dates, which can differ across rows. For context the nonoverlapping fixed sum was positive on 11 dates at ordinary costs and nine under stress, out of 20 partial scheduled dates. Eighteen dates had at least one contact.

## What the larger archive says

The existing [V15 timing comparison](../artifacts/model15/timing.json) on the roughly three-second ES archive prices 30,363 first visits with known paired results. Ordinary gross per first visit was +$0.187 [−$0.122, +$0.505] at the fixed deadline versus +$0.161 [−$0.016, +$0.340] on the early exit. Both lost more than $3.50 per visit after costs. Stressed gross was +$0.230 versus +$0.215. The ordinary comparison from 2025 onward was +$0.148 versus +$0.087. Intervals from V15 resample calendar months.

That earlier archive includes 176 visits already resolved at arrival. It also detects different contacts because the [sampling rate affects the price history](m15-cadence.md). These measurements cannot establish whether the difference came from sampling, the dates covered, or chance. The pilot supports investigating whether a delayed adverse crossing is followed by price recovery. Any fresh test must preserve losses on moves that continue and measure executable payoffs with protection. This follow-up measures no funded account, and the fixed hold has no stop. The small positive sample does not justify removing risk controls.

## Reproduction

Run `python -m tools.m18_hold` to recompute the summaries from the V15 and V18 files. Run `python -m unittest tests.test_m18_hold` for clock reservation, trigger direction, pairing, unknown settlements and cost accounting. With private [one-second matrices](m3-sources.md) and the original research dependencies, use `python -m tools.m18_hold --rebuild` to recompute all marks. The [replay](../tools/m18_hold.py) uses the frozen pilot triggers and verifies the early prices against V15. All three price columns ending in `_ticks` are offsets from the original ES visit price in quarter-point ticks.
