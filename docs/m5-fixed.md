# Model 5 · Why the stack lost on its chosen entries

The frozen stack lost **$2,290.26 on 408 simulated MES trades** from January 2025 through December 11, 2026. The chosen direction contributed $552.50 of the loss. The shared effect of the two exit paths contributed another $220.00. Together they lost $772.50 before the $1,517.76 modeled round-trip expenses. Changing direction alone would still leave a loss after costs.

| Contribution to the selected trades | USD | Share of net loss |
| --- | ---: | ---: |
| Chosen direction | −552.50 | 24.1% |
| Common component of the two paths | −220.00 | 9.6% |
| Fees and simulated slippage | −1,517.76 | 66.3% |
| **Net** | **−2,290.26** | **100.0%** |

## How the comparison works

At each actual decision, keep the timestamp, 10- or 30-minute horizon, stop distance and delayed fill. Let L and S be the gross dollars on the long and short paths. Let d be +1 for a selected long or −1 for a selected short. Then the selected gross equals **C + dD**, where C = (L + S) / 2 and D = (L − S) / 2. Reversing the position at that same entry gives C − dD. Subtract $3.72 once for the trade being considered.

The stack forecast a total of **+$1,928.56** from its chosen directions and **−$26.21** from the common component. The largest forecasting error was directional. The 2026 portion alone contributed −$536.875 of the realized −$552.50 directional total.

| Period | Trades | Chosen direction dD | Common C | Chosen gross | Opposite gross | Chosen net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2025 | 243 | −15.625 | +160.625 | +145.00 | +176.25 | −758.96 |
| 2026 through Dec 11 | 165 | −536.875 | −380.625 | −917.50 | +156.25 | −1,531.30 |
| Both years | 408 | −552.500 | −220.000 | −772.50 | +332.50 | −2,290.26 |

Amounts are USD. Halving a $1.25 tick can produce half cents in C and D. Cash uses whole cents.

## Where the common loss came from

A stop can close one side before the other. In the 123 pairs where neither side stopped, both timed exits used the same mark and C was zero. In the 264 pairs with one stop, C totaled **+$1,238.125**. In the 21 pairs where both sides stopped, C totaled **−$1,458.125**. Those 21 cases outweighed the benefit on the other paths.

This arithmetic describes the paired paths. It cannot tell us how the selected side would have performed without a stop. The number of stops becomes known only after entry.

## What changes with a shorter hold

All 350 selected 30-minute trades also had a 10-minute alternative at exactly the same fill. Keeping each chosen direction, the 30-minute plan earned −$1,035 gross and the 10-minute alternative earned +$725 gross. Each comparison carries $1,302 of expenses, leaving −$2,337 and −$577 respectively. Both the deadline and the stop distance change. The other 58 selections had only the 10-minute plan available and earned $46.74 net.

## Limits and reproduction

The [exit rules](m5-exits.md) enter at the first observed ES mark at least six seconds after confirmation. The holding clock starts at that fill. A protective stop triggers an exit after at least three seconds unless the time deadline comes first. The [account rules](m5-plan.md) allow one position at a time and require five minutes after an exit before another attempt.

The opposite sides totaled +$332.50 gross, or **−$1,185.26** after the same expenses. Eight opposite positions would still have been open at the next selected decision that day. Including the cooldown, nine would have blocked it. Risk budgets and later opportunities can change as well. These sums are comparisons on fixed entries. Only the original ledger represents a chronological account.

This [diagnostic](../tools/m5_fixed.py) was run after the final comparison. It makes no policy changes. With the private predictions, final ledger and summary in place and the archive dependency installed, run `python -m tools.m5_fixed` from the project root. Use `--folder PATH` to choose another Model 5 output directory. The tool checks unique decisions, prediction keys, coverage, both fills, the chosen execution and the ledger’s cash totals before printing JSON. The public package omits the private prediction table.
