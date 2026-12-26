# V23 · Why did losses cluster near $10,000?

The account began with $30,000 and could place a new order only if $20,000 would remain after reserving its planned risk. Once cash approached that floor, small differences in exposure could determine when the account ran out of room. **Similar ending balances conceal very different trading histories.**

[Rule and controls](m23-plan.md) · [Accounts](../artifacts/model23/accounts.json) · [Inverse accounts](../artifacts/model23/mirror_accounts.json) · [Trade ledger](../artifacts/model23/ledger.csv.gz) · [Risk changes](../artifacts/model23/risk.json)

| Prescribed trailing rule | Six seconds | Twelve seconds |
|---|---:|---:|
| Resolved signals | 2,804 | 2,804 |
| Blocked by an open position | 192 | 134 |
| Blocked by the capital floor | 0 | 890 |
| Blocked by the loss budget | 1 | 0 |
| Positions | 2,611 | 1,780 |
| Dates with one to three entries | 1,246 of 1,482 | 845 of 1,482 |
| Gross simulated result | −$225.00 | +$1,081.25 |
| Modeled costs | $9,712.92 | $11,071.60 |
| Net result | −$9,937.92 | −$9,990.35 |
| Ending cash | $20,062.08 | $20,009.65 |

The twelve-second account last entered on January 7, 2025. Its $9.65 of headroom could not accommodate even the minimum one-lot reserve of $21.22. Each later scheduled date remains in the denominator. A first floor denial can precede the last fill when a later signal requires less risk.

## Same entries, different management

In the stress case the fixed exit lost $9,986.73. Switching its **same 1,859 entries** to trailing exits lost another $952.50. Replaying the trailing account independently changed the total by just −$3.62. On the 1,770 common orders, trailing lost $1,007.50 more. Ten additional orders lost $97.20. The fixed account’s 89 displaced orders had lost $1,101.08. The three changes reconcile the small funded difference. The fixed-entry comparison can include hypothetical overlaps.

Increasing risk had a similar effect. The stressed split account gained 85 net contracts on 694 common decisions when the cap rose from $120 to $240. Those extra runner units lost $1,146.20 after costs. Changing eligibility for the early sale added $35.00. The larger account displaced 24 positions that had lost $1,106.83, leaving a difference of just −$4.37.

The ordinary $240 split account ended at $19,994.50. It last entered on February 2, 2024. The floor is a check at commitment. It cannot prevent an already open position from settling below that amount.

## Reading the records

The one-unit response rule is `full_dynamic`. The deterministic trailing control `full_trail` repeats it exactly. The learned veto is `base_dynamic`. In the mirror table `full_dynamic` reverses the original rule before funding. The [account conventions](m21-account.md) describe quantity, risk, ties, clocks and unknown prices. A 30-minute scheduled exit can be delayed by an interruption. For example, the November 17, 2021 ordinary short entered at 09:33:07 Eastern and settled at 11:50:25, well after the scheduled 10:03:01. No intervening executable price is established by that proxy settlement.

The [independent check](../quant/m21_reconcile.py) uses `verify_rule` with the original scores for either ledger. It recomputes the frozen band and stop width, checks penetration and decision times, and checks side, veto and inverse mapping. It then reconstructs quantity, payment, occupied time and ending balances from published contract legs. Run `python -m unittest tests.test_m23_funding` for synthetic direction, clock, altered-risk and mirror checks. The full V23 verifier also replays the observed price traces.
