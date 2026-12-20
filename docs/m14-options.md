# V14 · Would options-market conditions help?

**Adding lagged volatility and tail-risk data lost $9,456.46 across 1,743 trades.** It changed 1,841 approval decisions. Of these, 1,018 previous approvals disappeared and 823 new ones appeared. Across 1,079 shared completed entries it never changed direction. Ordinary execution lost $1,100.24 more than the settled main result, or $0.74 per scheduled date. A paired whole-month 95% interval for the daily change runs from −$4.94 to +$3.46.

The primary account has [one unresolved trade](m14-exits.md). Its later balances are provisional. The options model skipped that signal and resolved all trades. Under stress this alternative lost $10,000.34 and could no longer take positions after April 23, 2025. Its last loss exceeded the plan and left $19,999.66. Two accounts ending near the same reserve can conceal very different rates of trading.

## What went into the comparison?

We augmented the [annual regression](m14-learn.md) with six daily measures and two interactions, leaving training and execution unchanged. The [design](m14-plan.md) preceded the simulation. The following transformations use natural logarithms and fixed scales. All six standalone variables are clipped to [−3, 3].

| Cboe daily series | Transformation | Interpreted as |
|---|---|---|
| [VIX](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv) | log(VIX / 20) / 0.4 | Expected volatility over roughly 30 days |
| [VIX9D](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX9D_History.csv) | log(VIX9D / VIX) / 0.15 | Relative short-term pressure |
| [VIX3M](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv) | log(VIX / VIX3M) / 0.10 | Near versus longer-dated volatility |
| [VVIX](https://cdn.cboe.com/api/global/us_indices/daily_prices/VVIX_History.csv) | (VVIX − 100) / 25 | Volatility implied by VIX options |
| [SKEW](https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv) | (SKEW − 135) / 20 | Implied tail asymmetry |
| [VIX1D](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX1D_History.csv) | log(VIX1D / VIX9D) / 0.4 | Very short-dated relative pressure |

Multiply the short-term pressure variable by the reaction sign and separately by the hourly price move, clipping the latter product to [−4, 4]. A missing measurement contributes zero. A positive pressure reading can reflect higher demand for near-term protection. It cannot establish whether dealers are long or short gamma, the size of a call or put wall, or how a wall changed intraday.

## Timing and evidence

Use the latest New York Stock Exchange trading date at least two calendar days before the named futures session. This puts a full day between the observed market close and the next eligible evening open. The lag ranged from two to five calendar days. Use the same date for every index, without forward filling. SKEW was missing on November 29, 2024, affecting December 2 and 3. The first five inputs were available together for 1,731 of 1,733 scheduled dates including training.

The [Cboe VIX1D methodology](https://cdn.cboe.com/resources/indices/governance/Volatility_Index_Methodology_Cboe_1-Day_Volatility_Index.pdf) dates launch to April 24, 2023. We excluded the backfilled period. The first use was April 26, 2023. The coefficient remained zero until the January 2024 refit. All six indices were available together on 901 dates. VIX1D uses a business-time convention, so its ratio to VIX9D is only a relative measure. The histories lack original publication times and vintage records.

[Source fingerprints](../artifacts/model14/cboe.json), [lagged inputs](../artifacts/model14/lagged.csv.gz), [forecasts](../artifacts/model14/options.csv.gz), [orders](../artifacts/model14/options-ledger.csv.gz) and [results](../artifacts/model14/options.json) accompany the ZIP. A separate calendar and augmented least-squares calculation reproduced the lagged inputs and all 40,618 forecasts. No approval changed on independent replay. Searches for historical intraday options exposure produced no verified free multi-year series of signed dealer positions. [CME's Daily Bulletin](https://www.cmegroup.com/market-data/daily-bulletin.html) publishes settlements and open interest. Assigning those observations to earlier intraday decisions would use future information.
