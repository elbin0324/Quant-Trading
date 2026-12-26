# V19 · Which recoveries could use the account?

The [offline replay](../quant/m19_account.py) runs four independent paper accounts. Each starts with USD 30,000 and may hold one MES. The control acts on the first qualifying ES recovery. The challenger also requires the MES liquidation quote to confirm at that same second. Each runs separately with 6 and 12 seconds of delay. Leaving the cash idle earns zero in this experiment.

**A fully priced book can still come from a fragment of one day.** The account cannot verify the exchange calendar or prove that every opportunity was observed. Check the outer report's `coverage`, `calendar_verified` and `eligibility` before interpreting the counts. Artificial tapes demonstrate behavior only.

## One shared schedule

The ledger preserves every contact in session date, second and approach direction order. If two contacts share a second, direction −1 comes first. The earliest free contact at second *s* reserves the window through *s* + 600, exclusive. This happens before observing a recovery. A watch that never qualifies, a rejected order and an early exit all keep the same window. An earlier position must settle by the boundary or leave the account locked. A new watch exactly at the boundary can use settled cash.

For example, suppose the first watch begins at second 100 and never recovers. A second watch at 300 still counts as an overlap, even if its later signal looks profitable. A third watch at 700 can reserve the next window. This keeps both arms on the same opportunities and prevents an earlier favorable exit from buying extra attempts.

| Ledger status | What happened |
|---|---|
| `overlap` | Another reservation covers the contact. The balance stays blank to avoid revealing a later settlement. |
| `locked` | A previously committed position has an unknown outcome. |
| `pass` | The first recovery did not qualify. See `signal` for the reason. |
| `unconfirmed` | The challenger lacked simultaneous MES confirmation. |
| `floor` | Subtracting the reserve would leave less than USD 20,000. |
| `loss_budget` | The reserve exceeds USD 120 or would put the session below −USD 300. |
| `sent` | The simulation committed an order. Check `fill.reason` and `fill.net` for its outcome. |

## Cash at risk

Prices use quarter-point ticks. Cash and `risk` use USD cents. Both delays reserve the adverse distance from the current entry quote to the frozen stop, plus two ticks and 122 cents. One tick is worth 125 cents. A five-tick distance reserves 997 cents. The daily loss check uses realized session net minus the proposed reserve. Realized profits therefore increase the remaining daily allowance. Prior sessions affect the cash floor. The [fill rules](m19-fill.md) charge the observed spread through entry and exit prices.

The limits apply at commitment. The account books the full delayed loss, even if it breaches the reserve, session budget or cash floor. The ledger also exposes risk that a profitable exit can hide.

* On priced trades, `beyond_reserve` counts realized losses larger than the reserve. `interim_beyond_reserve` counts trades whose worst observed liquidation loss, including closing friction, exceeded the reserve. `over_order_risk` compares that same interim loss with USD 120.
* Each session's `peak_deficit` is the largest observed loss relative to opening cash, with zero as the lower bound. For each trade subtract earlier realized session net from `fill.mae_cents`. For example, an interim loss of USD 308.72 after an earlier USD 8.78 profit leaves a USD 299.94 deficit.
* `sessions_beyond_budget` counts deficits strictly above USD 300. `sessions_below_floor` counts dates when opening cash minus peak deficit was below USD 20,000, including dates that already opened below that floor. These checks cannot see movements between second marks. They measure exposure without changing order routing.

A missing required quote on a committed trade stops further trading across all dates in that account. Its `unknown` count becomes one, `complete` becomes false, and `net`, `ending`, the session breach counts and the paired comparison become unavailable. The affected date and subsequent dates have no definitive balance, peak deficit or daily net. Only `known_net` reports the subtotal of settled trades. A broken observation before commitment can instead leave the signal ineligible with no exposure.

## Separating confirmation from available cash

The two accounts can have different balances after an earlier trade. Each now records `risk` and `funding_status` at every reserved, ready recovery while unlocked, even if the challenger lacks confirmation. The financial test returns `allowed`, `floor` or `loss_budget` using only cash available before the decision. A locked row shows `locked`. A pass or overlap has no financial test. This additional check leaves all original orders, prices and cash unchanged.

On complete accounts, `avoided_losses` and `missed_gains` count dollars in cents from control trades that the challenger could have funded and declined for lack of confirmation. If both confirmation and funding failed, the control’s signed result goes to `joint_control_only`. The remaining single-account settlements go to `other_control_only` and `other_challenger_only`. The challenger minus control difference equals

    avoided_losses − missed_gains − joint_control_only − other_control_only + other_challenger_only

For example, after a USD 302.47 daily loss the challenger cannot place a new order. If it also lacks confirmation, a USD 21.22 loss on the control enters `joint_control_only` as −2,122 cents. Earlier reports credited that entire loss to confirmation. This breakdown describes two paths through the same opportunities. It cannot establish predictive value.

## Interpreting frequency

* `watches` counts all contacts. `reserved` counts windows after overlap removal. On those windows `ready` counts eligible ES recoveries and `approvals` counts recoveries accepted by the signal policy. These counts continue independently of cash and exposure locks. `approval_days` bounds the number of dates on which this policy could trade.
* `sent` counts commitments. `n` counts priced settlements. The difference is `unknown`. `active` counts dates with at least one settlement. No minimum or maximum trade count affects routing.
* `activity.hist` counts supplied dates with zero, one, two, three or at least four settlements. The mean uses actual counts, including idle dates. `activity.pass` checks a mean between one and three inclusive and one to three settlements on a strict majority of supplied dates. It is null for an unresolved account or an empty calendar.
* `complete` means every committed order has a valuation. Even zero commitments meet that definition. A true `activity.pass` describes arithmetic on the supplied dates only. A frequency claim requires a separately registered calendar, complete coverage and a reconciliation of every missed session.

Run `python -m unittest tests.test_m19_account` for [synthetic accounting checks](../tests/test_m19_account.py) covering window boundaries, cash limits, quote loss and idle dates.
