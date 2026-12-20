# V18 · What risk did the ten-minute hold carry?

**The longer hold earned more in the one-second pilot and exposed the account to larger losses.** On the 72 nonoverlapping entries its largest observed adverse excursion was $223.72 under ordinary assumptions, compared with $119.97 under the earlier exit. The $223.72 position closed at a $192.47 loss. None of the holds that went more than $120 underwater ended as a net winner.

[Protocol](m18-plan.md) · [Exit comparison](m18-hold.md) · [Observed excursions](../artifacts/model18/risk.csv) · [Daily risk and uncertainty](../artifacts/model18/risk.json)

## How the loss was measured

Use the same side and actual simulated entry for both paths. Take every available ES one-second close from entry through each exit inclusive. At each mark, compute the adverse change from entry at $5 a point for one MES, adding the full round trip once. Use $3.72 after the ordinary six-second delay and $6.22 after the stressed twelve-second delay. The largest loss is the observed maximum adverse excursion. The entry mark itself incurs the fee.

The $120 comparison uses the original planned allowance. The $300 comparison uses the daily budget. Neither threshold changed these trades. The earlier rule closes at the first of either barrier plus delay or the ten-minute deadline. Holding changes both profit-taking and protection.

| Opportunities | Execution and exit | Worst observed excursion | Above $120 | Combined excess above $120 | Net on those above $120 | Worst settled net |
|---|---|---:|---:|---:|---:|---:|
| All 83 | Ordinary early | $119.97 | 0 | $0 | $0 | −$88.72 |
| All 83 | Ordinary ten minutes | $238.72 | 2 | $222.44 | −$377.44 | −$192.47 |
| All 83 | Stress early | $64.97 | 0 | $0 | $0 | −$64.97 |
| All 83 | Stress ten minutes | $208.72 | 3 | $161.16 | −$378.66 | −$154.97 |
| Reserved 72 | Ordinary early | $119.97 | 0 | $0 | $0 | −$88.72 |
| Reserved 72 | Ordinary ten minutes | $223.72 | 1 | $103.72 | −$192.47 | −$192.47 |
| Reserved 72 | Stress early | $57.47 | 0 | $0 | $0 | −$44.97 |
| Reserved 72 | Stress ten minutes | $182.47 | 1 | $62.47 | −$151.22 | −$151.22 |

In the reserved set the same March 26 position exceeded $120 under both assumptions. Later entry changed the observed path, so stress can show a smaller loss on a particular trade. Knowing that a position eventually exceeded a threshold could not have informed its original entry.

## Does the gain survive daily variation?

Reserve the full ten minutes at the first eligible contact before inspecting outcomes. Apply the identical reservation to both exits. The 72 selected positions do not overlap. At each entry combine realized net from earlier trades on the date with the current position's most adverse net mark. Take the largest deficit relative to the start of the session. No observed date crossed $300. This check leaves the original selections fixed and does not implement a funded risk gate.

| Execution | Early net per date | Ten-minute net per date | Paired change per date | Worst session deficit, early / ten minutes |
|---|---:|---:|---:|---:|
| Ordinary | +$5.86 [−12.45, +26.80] | +$39.48 [−1.59, +83.23] | +$33.625 [−7.066, +75.312] | $127.38 / $197.35 |
| Stress | +$6.17 [−13.40, +27.47] | +$38.55 [−3.33, +86.43] | +$32.375 [+0.625, +67.939] | $77.26 / $168.60 |

The stressed difference has a positive lower endpoint. Both absolute ten-minute return intervals include losses. We resampled the same 20 partial dates, including two idle dates, in 5,000 paired draws with seed 4017. Each bracket uses the 2.5th and 97.5th percentiles. This measures variability among the available dates. It cannot account for dependence across dates, the decision to examine this pilot after observing a gain or missing hours of the day.

## What the tape missed

Of 83 ten-minute paths, 79 lacked at least one intervening second under each execution assumption. On the 72 reserved ordinary paths, 40,607 ES second marks were available and 2,240 were absent. Under stress 40,182 were available and 2,231 absent. In each case 69 of 72 paths had missing marks. Even a second with a closing print can contain a more adverse price. The reported maxima give a lower bound on excursions along a fuller ES price path under the same nominal entry and cost. A real MES fill could differ in either direction.

To reproduce the check with the research dependencies, run `python -m tools.m18_risk` after the hold comparison and `python -m unittest tests.test_m18_risk`. With the [private one-second arrays](m3-sources.md), add `--rebuild` to the first command to recalculate tick excursions from the original closes. The [calculation](../quant/m18_risk.py) records adverse ticks before fees, the first second at that maximum and the number of observed marks. It requires priced entries and settlements, verifies agreement with the earlier hold ledger and rejects overlapping reserved exposures.
