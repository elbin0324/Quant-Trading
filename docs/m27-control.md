# V27 · When can the account trade again?

A sweep offers a decision at the first observed break. A qualifying response about a minute later offers a second decision. If a previous position or order still occupies the account, that opportunity expires. A discretionary decision at +1R can change which later signals are reachable. A loss can also make a later order unaffordable after the position closes.

[Design](m27-plan.md) · [Controller](../quant/m27_control.py) · [Order ledger](../artifacts/model27/ledger.csv.gz) · [Daily accounts](../artifacts/model27/daily.csv.gz) · [Training labels](m27-learn.md)

## Reading the ledger

Each policy, funding convention and delay has its own cash and its own row at every clock. The session date and second identify the public event. The row combines the original decision with later management and settlement for audit. The forecast at entry sees only the current market state, original direction, planned stop distance, realized session result so far and feasible size limit.

| Status | What the account knew |
|---|---|
| `occupied` | An earlier commitment had yet to settle in full. The row withholds the earlier payoff, eventual interruption and resulting budget. |
| `halt` | An interruption affected a settled commitment. No more entries this session. |
| `floor` | Opening equity plus settled session net, less $20,000, could not cover one contract's planned risk. This reason takes priority when several limits fail. |
| `loss_budget` | The daily allowance or the position cap could not cover one contract. |
| `wait` | The policy stayed flat. The anchor always skips a response when available. |
| `sent` | The account committed a side and quantity. All triggered sales incur the applicable delay. |

At a flat clock let P be the settled session result in cents. The available amount before the per-position cap is the smaller of 30,000 + P and opening equity + P − 2,000,000. Both expressions move by exactly the net result of each completed position. For example, when a session begins with $20,500 and P is −$150, the daily budget permits $150 and the floor permits $350. The $120 position cap then binds. Each contract reserves 125 times the stop distance in ticks plus 372 or 622 cents of fees and modeled friction. Divide the available amount after the cap by that reserve, round down, and restrict the result to zero through three. Actual loss can exceed the reserve.

The field `limit` is the maximum quantity available to the model. A baseline sweep takes one contract if feasible. The learned policy can wait or choose a feasible quantity and either side. Positive forecasts of both direct net and advantage are required to enter. The selected forecasts are total position dollars. A selected wait or immediate review sale has zero forecast relative to itself. Blank estimates mean there was no model decision.

The audit field `touch_s` records an actionable +1R observation. Only a learned choice at that mark populates `review_s`. An empty review and `mode=trail` mean that no discretionary instruction replaced the original protection. A split leaves one sale and the remaining runner under separate instructions. The position stays occupied through the later settlement, `release`. At that exact second, settlement precedes any fresh entry. No pending order can be withdrawn to accept a better signal.

## What the session comparison measures

On training dates, every eligible clock also gets hypothetical trials starting flat at P equal to $0 or −$150. Force a wait or a feasible order. After its last sale, advance to the first event at or after release, update cash and run the fixed continuation for the rest of that date. A disrupted branch ends there. At a review, compare each available exit with sending a delayed sale of all units, using the same pre-entry P. Each branch already includes its whole position net, including partial proceeds. No earlier sale is counted twice.

The controller can reuse a continuation from the same next event and same exact settled P within a session. The reference rule and morning equity are fixed for that comparison. A later price can change the resulting training label. It cannot change the current observation or be used to select the best later trade. The [estimator](m27-learn.md) explains the role of the downside penalty, including cases where later trades agree but the utility differences change.

## Continuous and daily accounts

The primary account begins with $30,000 once. The separate daily diagnostic begins each session with a new $30,000 balance and drawdown of zero. When continuous opening capital is at least $20,300, the daily allowance binds at least as tightly as the floor throughout the session. Given the same policy and delay, both accounts must then choose the same positions and realize the same daily net. Opening below $20,300 allows the floor to change feasible size and every subsequent decision. The diagnostic measures that effect across dates and cannot be read as one self-financing balance.

Each completed position contributes its maximum observed loss, maximum observed gain and within-position drawdown. The account combines that drawdown with the drop from its previous marked peak to the position low. A partially sold unit contributes its realized proceeds on later marks. The continuous maximum carries across idle dates. The daily diagnostic measures each day separately.

## What extra buying capacity changed

The learned accounts always opened above $20,300. The continuous and daily versions therefore made the same decisions. The anchor opened below that threshold on 363 dates at six seconds and 770 dates at twelve seconds.

Raising the Joint position allowance from $120 to $240 expanded the available size at many clocks. No actual order changed. The [account comparison](m27-stats.md) therefore gives no estimate of profitability from increasing the size of a trade.

| Continuous Joint account | 6 seconds | 12 seconds |
|---|---:|---:|
| Clocks available for a funding check | 6,424 | 6,424 |
| Clocks allowing a larger quantity under $240 | 875 | 1,055 |
| Of those, clocks where the account entered | 9 | 13 |
| Of those, clocks converted from a budget refusal to a voluntary wait | 5 | 7 |
| Largest reserve actually used | $86.16 | $93.66 |

To reproduce the comparison, match continuous `joint` and `higher` rows by date, second and delay. Count rows with an observed `limit`, then those where it increased. Compare `status`, `side`, `qty`, `mode` and `net_cents` at each such clock. Divide the maximum `risk_cents` by 100.

## Independent checks

`verify_funding` reconstructs available cash from the prior close and posts each order's net only at final release. It checks occupation, interruption, all three possible sizes, headroom, denial reasons and agreement of the two funding conventions on eligible dates. It reads the published ledger and daily rows without using the model or price paths.

`verify_anchor` compares the continuous anchor at both delays with the archived [V24 hold account](m24-funding.md). It checks every sweep's status and quantity, each funded side, reserve, release, gap indicator, cash and marked excursions, and each scheduled date's activity, costs, ending balance and running drawdown. The added response clocks cannot change those results. Run `python -m unittest tests.test_m27_control` for synthetic checks of displaced trades, binding instructions, delayed exits, headroom, interruptions, missing settlement and altered ledgers.
