# V29 margin sensitivity for Canada

This diagnostic was added after the main study. It replays the primary policy’s existing signals and varies the maintenance requirement. It does not establish eligibility for a specific SPY position or account.

## Why the assumed rate matters

[IBKR Canada’s rules for Canadian residents](https://www.interactivebrokers.ca/en/trading/margin-stocks.php?hm=ca&ex=us&rgt=1&rsk=0&pm=0&rst=101004010808010801) describe 50% margin for ordinary marginable stocks and 30% for qualifying securities. The page lists US stocks underlying OCC-listed options in the reduced long category. For approved short positions, initial and maintenance rates are equal, with a minimum of USD 2.50 per share. IBKR can raise requirements. It lists a USD 2,000 minimum for margin use and no portfolio margin for Canadian customers. Cash and RSP/TFSA accounts require 100% on longs. The simulation assumes a USD margin account, reusable proceeds and available shares to short. USD 25,000 is the study’s capital floor.

At 2× exposure and a 50% requirement, a fully invested account would use all its equity as margin. The simulated funding buffer and share rounding leave some room. On a short, a price increase both reduces equity and raises the margin requirement.

| Starting period and price tape | 2× at 30% | First 2× breach at 50% |
| --- | --- | --- |
| January 2025, main | None observed | Trade 7, January 7, 2025 |
| January 2025, alternate fills | None observed | Trade 8, January 10, 2025 |
| January 2018, main | None observed | Trade 10, February 7, 2018 |

The same first breach occurred under ordinary and stressed execution in each row. All were shorts. The January 7 result depends on the 13:41 Eastern bar. Its high was USD 595.2308 on the main tape and USD 591.11 on the alternate tape. The model checks adverse intraminute extremes while protection has not triggered, plus pre-exit exposure. The simulator settles the current position and blocks new entries after a breach. It cannot tell us whether or how IBKR would liquidate.

The 1× primary had unchanged results with a 50% check added. The 1.8× profile already used 50%. Both 2× and 3× originally used 30%. A 50% requirement rules out the full 3× allocation. In a separate instantaneous 3% adverse jump at each recent ordinary 3× entry, 210 of 236 shorts and none of 241 longs fell below the modeled 30% requirement. These are hypothetical shocks, with no estimated probability.

## Costs and stops

In the 2025 restart, the 474 ordinary primary trades earned USD 322.43 gross. Fees of USD 1,225.80 and execution penalties of USD 409.80 left a loss of USD 1,313.17. Dividing by 20,490 shares entered gives **1.57 cents gross against 7.98 cents of round-trip costs per share**.

On May 19, 2025 a long position of 52 shares had USD 120.86 reserved. Both minute archives show USD 588.51 at the 11:55 Eastern open, below the USD 589.10 stop. That led to a simulated exit at USD 588.50 and a USD 151.36 loss. The 20 separate samples from that minute ranged from USD 592.80 to USD 592.97. They cannot resolve a possible isolated print between observations. The USD 150 per-position budget limits planned exposure only.

The [US stock and ETF fixed schedule](https://www.interactivebrokers.ca/en/pricing/commissions-stocks.php) proxy charges USD 0.005 per share with a USD 1 minimum per order and a 1% cap. The model adds USD 0.000003 per share each way, USD 0.0000206 times sale value and a USD 0.0002 reserve per sold share. The reserve and sale rate are [constant research assumptions](sp-markets.md). Actual historical charges vary. Ordinary execution adds one adverse cent per share per fill. Stress adds a minute of delay to discretionary instructions and charges two cents per share per fill. The model excludes financing, borrow, currency conversion, taxes and data subscriptions.

## Reproduction

From the project root with the research dependencies and a C++17 compiler, run the following with the two local SPY tapes. A new filename prevents replacing saved results. Omit `--alternate` to reproduce only the main rows.

```sh
python -m quant.m29.margin --tape data/m29/all.npz \
  --alternate data/m29/alternate.npz --out margin-check.csv
```

The script checks tape hashes and reads the saved proposals and opposite votes from `artifacts/model29/{recent,history}`. It verifies each original main profile’s trade count, gross, fees, execution penalties and net against its summary. The alternate replay substitutes prices for execution and sizing only. It keeps the saved signals.

In the [diagnostic CSV](../artifacts/model29/margin.csv), `maintenance_pct=0` means the check was disabled. `later_unfunded` counts rejected proposals on dates after the last funded trade. The stressed recent primary signals at 2× and 3× on the main tape ran too low to keep funding trades even under 30% maintenance. A zero breach count alone cannot establish viability. The `shock3` counts apply separate hypothetical jumps to observed entries and use recorded transaction costs. No orders are sent.
