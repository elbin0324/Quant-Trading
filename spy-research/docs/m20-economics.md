# V20 · What did confirmation actually change?

The [account audit](../quant/m20_economics.py) checks the [frozen V19 decisions](m19-signal.md), quotes and cash. **The confirmation rule can improve relative net just by avoiding trading costs.** Whether it identifies future price movement is a separate question. The examples below use invented quotes. The [historical clock check](m20-eligibility.md) calculates no fills.

## When can a quote confirm?

Use quarter-point ticks. Let P be the pivot, d the direction, B the frozen half excursion, z = ceil(B/4) and R = P − d(B − z) the recovery threshold. E is the MES entry side, L the liquidation side and w the displayed spread. Entry room r = d(P − E) must be at least three ticks. The following three expressions give the same signed margin of confirmation.

```text
d(L − R)
B − z − w − r
d(ES Last − R) − d(ES Last − L)
```

The audit records this margin as `confirmation_slack_ticks` and the last two terms as `es_recovery_excess_ticks` and `es_to_liquidation_ticks`. Among otherwise ready controls, the challenger accepts exactly those with nonnegative margin. Fixing B, w and r determines confirmation completely. A comparison between the two policies therefore measures the effect of applying this filter, including its mechanical selection on price and risk.

If B = 8 and w = 1, the maximum confirming room is 5 ticks. At exactly R, a one-tick difference in which side last traded could explain confirmation. For example, suppose ES and MES had identical one-tick books and the ES trade occurred at the threshold. The long comparison passes if that trade was at the bid and fails if it was at the ask. Testing this explanation needs synchronized ES trades and **both** books. Neither existing two-stream recording captures all three inputs.

The geometry table includes reserved watches whose status is `ready` or `room`. Its `event` is the zero-based index into the baseline event list. If B − z − w falls below three, no confirming quote at that width leaves enough room. For a ready signal the actual distance to the stop is d(E − stop). Subtracting the confirmation margin gives the smallest possible stop distance at a confirming quote of that width, with the stop fixed. The corresponding `minimum_confirmed_reserve_cents` includes two adverse ticks and 122 cents. It is null if the stop is unavailable or the width rules out confirmation. It does not change the [actual reserve](m19-account.md).

## Separating price movement from costs

Use the midpoint M and spread w of each displayed MES book, and h = 0 ordinary or 1 stressed tick per fill. For one priced trade the exact identity in dollars is

```text
net = 1.25 × [d(M_exit − M_entry) − (w_entry + w_exit)/2 − 2h] − 1.22
```

The [execution audit](m20-execution.md) separately checks which packets were visible. This calculation retains the sampled entry and exit clocks. A two-sided spread is paid through the prices and the formula decomposes that cost once. The signed midpoint movement from decision to fill, `prefill_mid_half_ticks`, is unearned. The signed movement after fill includes the delay between triggering and settling an exit. Neither the decision price nor the trigger price guarantees execution.

Each scenario records the width at both fills in whole ticks. It sums midpoint movement and the two half-spreads in **half ticks** to preserve half cents. One half tick is 62.5 cents. `stress_ticks` uses whole ticks. Fees and net use integer cents. A flat midpoint and one-tick spread on each fill cost $2.47 ordinarily or $4.97 under stress. Skipping that trade gives the challenger those gains *relative to control*, even if its own net is zero. The [test](../tests/test_m20_economics.py) checks both the identity and the distinction.

## Which orders explain the difference?

Group totals carry the sign of the account that actually settled the trade. In `paired.challenger_minus_control`, a negative cost difference means the challenger paid less.

| Group | What the books show |
|---|---|
| `shared` | Both settled the identical order. It cancels from the difference. |
| `filter_only` | Control traded. Challenger could fund the order and skipped it on confirmation. |
| `joint_control_only` | Control traded. Both confirmation and funding blocked the challenger. |
| `other_control_only` | Confirmation passed, but earlier losses or gains left only control able to fund this trade. |
| `other_challenger_only` | Only the challenger could fund a confirmed trade. |

A shared fill appears once in `settlements` with both account names. The audit checks routing, running balances, daily deficits, losses beyond the session budget, the cash floor and the paired decomposition. An unpriced commitment leaves an `unknown_event`, locks that book, and sets the paired comparison to null. The corresponding settled subtotal describes only already priced orders. A book with no commitments is trivially priced. Check the settlement count and `filter_only_observed` before interpreting any difference.

The activity bounds count pre-funding approvals and dates with an approval on the recorded reserved contacts. They cannot bound hidden opportunities. `dates_with_82799_paired_seconds` counts records spanning every slot of the 23-hour grid with both observations. Use the [calendar](m20-calendar.md) for actual exclusions, pauses, missing sessions and restarts. The overall cadence and period net remain null. Even fully priced orders on an incomplete tape cannot establish the outcome for a declared evaluation period.

Run `python3 -S -m unittest tests.test_m20_economics` from the project root. With the research dependencies, `python -m tools.m20_replay --fixture` exercises the integrated audit on invented packets.
