# V17 · Could accepting more orders restore regular trading?

**Relaxing the gate increased ordinary fills from 380 to 969. Only 329 of 1,231 dates had one to three trades.** The extra fills lost $952.03 after costs. Even before applying any limits, the expanded list had proposals on only 413 dates.

[Follow-up plan](m17-pace-plan.md) · [Yearly results](../artifacts/model17/pace.json) · [Order ledger](../artifacts/model17/pace.csv.gz)

## One cutoff set each January

Both simulations restart with $30,000 in January 2022. The first uses the original V17 breadth rule. The second keeps every original proposal and allows a nonzero directional forecast to trade if its estimated gross also reaches the prior years’ 90th percentile. The score is C + |D| dollars. Each cutoff includes all prior out-of-sample cash forecasts since 2021, including passes and ES fallbacks. No current-year score enters its own cutoff. No tie occurred in this replay.

| Year | Earlier scores | Cutoff, dollars | Current cash clocks | Proposals | Ordinary fills | Dates with 1–3 fills | Ordinary net | Stressed net |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2022 | 2,407 | 1.713 | 2,527 | 703 | 681 | 127 / 250 | −433.32 | −1,724.66 |
| 2023 | 4,934 | 2.946 | 2,419 | 84 | 84 | 64 / 248 | −1,347.48 | −1,568.73 |
| 2024 | 7,353 | 2.440 | 2,507 | 37 | 35 | 22 / 249 | −570.20 | −610.20 |
| 2025 | 9,860 | 2.015 | 2,420 | 94 | 87 | 52 / 247 | +1,681.36 | +1,685.11 |
| 2026 through December 11 | 12,280 | 1.823 | 2,286 | 82 | 82 | 64 / 237 | −228.79 | −400.04 |

The cutoff gave 27.8% participation in eligible slots during 2022 and 1.5% in 2024. New trades clustered. In 2022 the ordinary account went from 144 active dates to 206, yet both versions had 127 dates with one to three fills. The increase in dates with four or more offset the increase in active dates.

## Where did the incremental money go?

All 613 added proposals forecast gross below the ordinary $3.72 cost. Their mean forecast was $2.56. The diagnostic deliberately accepts those trades. The stress case uses the same proposals, twelve-second delays and $6.22 per round trip.

| 2022 onward | Proposals | Fills | Session loss limit | Halted | 1–3 fills | Gross | Costs | Net |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original, ordinary | 387 | 380 | 3 | 4 | 204 | +1,406.25 | 1,413.60 | −7.35 |
| Expanded, ordinary | 1,000 | 969 | 25 | 6 | 329 | +2,706.25 | 3,604.68 | −898.43 |
| Original, stress | 387 | 377 | 6 | 4 | 206 | +2,225.00 | 2,344.94 | −119.94 |
| Expanded, stress | 1,000 | 966 | 28 | 6 | 329 | +3,390.00 | 6,008.52 | −2,618.52 |

There were no occupancy or account-floor blocks, cancellations or unresolved exits. Session loss limits and trading halts after interruptions changed which original orders could fill.

* **Ordinary.** The 599 added fills forecast −$697.13 net. They earned $1,276.25 gross against $2,228.28 in costs. Ten original trades worth −$60.95 were displaced. The net change was −$891.08, or −$0.72 per scheduled date [−$3.46, +$2.25].
* **Stress.** The 598 added fills forecast −$2,190.16 net. They earned $1,168.75 gross against $3,719.56 in costs. Ten original trades worth −$95.95 were displaced and one previously blocked trade lost $43.72. The net change was −$2,498.58, or −$2.03 per scheduled date [−$5.07, +$1.08].

Since 2025, both expanded accounts completed 169 trades and had one to three fills on 116 of 484 dates. Net reached +$1,452.57 ordinary and +$1,285.07 stressed, driven by 2025. Changes against the original rule were +$3.65 [−$0.39, +$9.03] and +$2.94 [−$0.72, +$7.99] per date. All four paired intervals include losses. They use 5,000 whole-month draws with seed 4017, preserving idle dates and keeping the original funded paths fixed.

This was a diagnostic chosen after reviewing V17. A percentile calibrated on prior scores did little to stabilize attendance, and the added trades failed to cover costs over the full period. This cannot establish what a different source of information might support. No threshold was selected for use.

Run `python -m tools.m17_pace` to reconstruct the accounts from published V17 clocks, paths and original forecasts. The [implementation](../quant/m17_pace.py) uses the same account replay as V17. Run `python -m unittest tests.test_m17_pace` for checks on cutoff timing, ties, direction and displaced trades.
