# V21 and V22 · What did the higher risk limit buy?

In V21, raising the split account’s position limit from $120 to $240 increased the ordinary historical net by $1,680.05. **Only one of the three added positions was too expensive for a single contract under the old cap.** That position lost $114.97. Most of the difference came from carrying more contracts on the same decisions. In V22 the Market forecasts approved no entries at either horizon. Those accounts provide no evidence for a size comparison.

[Account mechanics](m21-account.md) · [V21 results](../artifacts/model21/risk.json) · [V22 results](../artifacts/model22/risk.json) · [Calculation](../quant/m21_risk.py)

## Hold the management rule constant

Compare two complete funded accounts with identical opportunities, direction, delay and management instructions. Match positions by session date, second and market side. Sizing a position can change which legs it contains, whether future positions can fit and how much daily loss allowance remains.

For each shared position calculate the value of one contract at the runner’s actual exit price after round-trip friction. The change in quantity times this value is the **size effect**. In a split account the first lot tries for a +1R exit only when at least two lots can be held. If a change in quantity makes the early sale possible, add the value of that sale minus the runner. Reverse the sign if the new account can no longer split. This **partial effect** can be zero if both instructions settle at the same price. It includes the full waiting time after a trigger.

Finish with the net from positions unique to the larger account less the signed net of positions unique to the smaller one. The two rerouted accounts can hold different quantities at later decisions even on the same day. The comparison measures the combined historical consequence under the specified order simulation.

| Split, $240 compared with $120 | Six seconds | Twelve seconds |
|---|---:|---:|
| Common positions | 61 | 63 |
| Changed quantity | 56 | 59 |
| Extra contracts on common positions | 87 | 94 |
| Runner gross on those extra lots | +$1,575.00 | +$1,876.25 |
| Extra costs | $323.64 | $584.68 |
| Size effect after costs | +$1,251.36 | +$1,291.57 |
| Partial effect | +$347.50 | +$277.50 |
| Added positions, signed net | 3 for −$211.16 | 5 for +$348.90 |
| Displaced positions, signed net | 5 for −$292.35 | 3 for −$147.41 |
| Total change | **+$1,680.05** | **+$2,065.38** |

Of 40 ordinary cases where the early leg became eligible or ineligible, 21 settled differently from the runner. Under stress 26 of 49 settled differently. All five added stressed positions had one-lot reserves above $120. A loss-budget block in the order ledger can also arise from the remaining session allowance. The audit checks the one-lot reserve separately before describing a block as necessarily exceeding the old position limit.

## When the partial sale masks a loss on extra size

Consider a [synthetic example](../tests/test_m21_risk.py) with R of 50 ticks and six seconds of execution delay. One lot requires $66.22. At $120 the account takes one, at $240 it takes three. The early leg eventually sells 20 ticks above entry, while each runner settles 15 ticks below. Copying the losing runner twice costs $44.94 including friction. Replacing one copy with the early sale recovers $43.75. The larger account still earns **$1.19 less**. Both long and mirrored short tests produce the same result.

## Reading the output

`quant.m21_risk.risk(ledger)` returns five comparisons for each delay using the [V21](../artifacts/model21/ledger.csv.gz) or [V22](../artifacts/model22/ledger.csv.gz) ledger. The other comparisons isolate variable size from a single contract and the higher limit without early sales. Dollar amounts are stored as signed integer cents. `added_prior_status` and `displaced_new_status` count the other account’s recorded reason. The subset `added_over_old_cap` requires a one-contract reserve exceeding $120 even before accounting for that day’s losses.

`complete` requires every submitted position to be priced. `supported` additionally requires at least one funded order in either account. An empty comparison has zero aggregate dollars by arithmetic. It cannot answer whether a change would help. A missing committed price leaves the entire difference unavailable. Run `python -m unittest tests.test_m21_risk` for synthetic quantity changes, budget displacement, unknown exposure and both management horizons.
