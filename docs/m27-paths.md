# V27 · Decision clocks and delayed settlements

[V27's plan](m27-plan.md) uses two different instants at which a flat account may choose a side and size. [The loader](../quant/m27_paths.py) keeps all 4,233 [V24 sweeps](m24-plan.md). The 3,157 [V23 responses](m23-plan.md) add 3,152 new decision clocks. Five responses coincide with another sweep at exactly the same second. Their marks agree, and the sweep takes priority. The resulting 7,385 clocks include the 2020 training year. A response can only add a later decision. Whether it ever appears cannot change the original sweep.

Two levels can break on the same observation. At twelve earlier breaches the opening range had priority, then the pre-open range supplied the later qualifying response. The two levels had different protective distances in eleven cases. Each decision retains the risk of its own level. The loader checks every response against the original breach time, direction and observed price. A change of level requires a recorded collision at that breach.

## How the accounting works

Every clock has both signs and both execution delays, giving 29,540 paths. For each quantity from one through three, a live first +1R review can close all units, keep the fixed target or trail all units. Quantities two and three also allow selling one and trailing the rest. This gives 324,940 alternatives including coincident outcomes and sizes later excluded by funding. If +1R never becomes actionable, the account has no management choice. These alternatives are dependent observations on the same historical markets.

A full exit at +1R sends a delayed market instruction. The achieved price may differ from +1R. In a split, all contracts remain exposed through the first sale's fill. The sold unit then stays at its realized value while the remaining contracts follow each observed mark until their own delayed fill. The position occupies the account until the final sale. An interruption affecting an exposed leg halts subsequent entries for the session. An unpriceable commitment invalidates the run.

For each path the account starts the trade at zero incremental value and charges the entire round-trip cost at entry for marked risk. Each tick of a still-open unit changes value by $1.25 in the chosen direction. Maximum adverse and favorable excursions measure the worst loss and best gain from that starting value. Drawdown measures the largest fall from any running peak, including zero. All account amounts use integer cents. Observations come from historical ES marks, so these measures miss intervening price moves and cannot establish executable MES prices.

## Replay evidence

The V23 archive stored only evaluation traces. The additional 353 training traces in `artifacts/model27/seed.json.gz` come from the original ES files after checking the V23 source digests. Reconstruction uses the V24 and V23 archives and that supplement. It checks each original path, including displaced responses, against observed seconds, protective triggers, scheduled deadlines, delays and fees. It also rejects conflicting prices on shared timestamps.

The `audit_legacy` check compares these settlements to earlier funded ledger rows on the retained clocks. All 67,429 rows matched on gross and net cash, release and review times, interruption status, both excursions and drawdown. The counts include the same decision across multiple account policies.

| Earlier ledger | Matched rows | With a split |
| --- | ---: | ---: |
| V24 hold | 23,539 | 3,561 |
| V23 prescribed side | 26,738 | 4,144 |
| V23 opposite side | 17,152 | 2,081 |

Run `python -m unittest tests.test_m27_paths` for synthetic checks of priority, direction, delays, partial exposure, gaps and missing evidence.
