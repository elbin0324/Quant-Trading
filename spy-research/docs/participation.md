# MNQ participation and three-minute continuation

## Fixed historical test

Large directional moves on unusually high volume may reflect orders that take
several minutes to execute. Test whether following these moves earns more than
staying flat after a one-minute delay and trading costs. The 2026 pilot
informed the question. This protocol fixes one rule before measuring its
returns on the earlier November 2022 through November 2025 history. There is
no parameter search, model selection, direction flip or second chance on this
period. A future change requires fresh observations.

Use the one-minute Eastern CSV produced by `python -m quant.outrights`.
That step chooses one outright using the preceding observed day's volume in
the 09:30–16:00 New York window. Keep the contract audit with the CSV. Each
day uses that choice throughout, even when it has missing bars. There is no
price adjustment or exposure across rolls.

The study covers the first through last dates in the selected file. Use
scheduled full U.S. equity sessions only. This fixes the sample by the
cash-market calendar even on holidays when futures traded. Exclude weekends
and the following full closures or early closes. Dates in the table use
month-day order.

| Year | Closed | Shortened |
| --- | --- | --- |
| 2022 from November | 11-24, 12-26 | 11-25 |
| 2023 | 01-02, 01-16, 02-20, 04-07, 05-29, 06-19, 07-04, 09-04, 11-23, 12-25 | 07-03, 11-24 |
| 2024 | 01-01, 01-15, 02-19, 03-29, 05-27, 06-19, 07-04, 09-02, 11-28, 12-25 | 07-03, 11-29, 12-24 |
| 2025 through November | 01-01, 01-09, 01-20, 02-17, 04-18, 05-26, 06-19, 07-04, 09-01, 11-27 | 07-03, 11-28 |

January 9, 2025 was the national day of mourning for Jimmy Carter. Keep all
other scheduled sessions within the file boundaries, including entirely
absent dates. Record missing minutes and never fill gaps with stale prices.

## Decision and execution

1. The first 20 eligible dates initialize rolling histories. At 09:40,
   09:45 and every five minutes through 15:50 inclusive, take the three
   completed bars immediately before decision time `t`. For 09:40 these are
   the minutes starting at 09:37, 09:38 and 09:39.
2. Sum volume and compare with the median of the same three-minute sum on the
   previous 20 eligible dates. Each date uses its own selected contract. Require
   all three minutes today and on all 20 prior dates, a positive median and
   current volume at least 1.5 times that median. Update every slot each day,
   including dates with missing observations and dates when trading has halted.
3. Require a positive three-minute high-low range and an absolute move from
   the first open to the last close of at least 70% of the range. Buy one MNQ
   on a rise or sell one on a fall. Enter at the open one minute after `t` and
   exit at the open four minutes after `t`. For 09:40, enter at 09:41 and exit
   at 09:44. Ignore intervening highs and lows. All exits are timed.
4. Skip a missing entry. If the exit minute is missing, charge the first
   subsequent observable open that day and flag the delay. Keep the position
   occupied until then. If no such open exists, stop the study and report the
   unresolved position. Never remove that day's loss or substitute a new
   contract.
5. Apply the project defaults at the signal and entry. Permit one position,
   20 trades per day, 60 seconds of cooldown after exit and at most four
   consecutive net losses. Stop new entries after a realized USD 150 daily
   loss. The standard entry check also reserves 48 ticks plus exit friction
   and both fees against that budget, USD 26.22 in the base case. This is
   only an entry check. There is no protective stop or target. A single trade
   can exceed the reserve and the daily loss threshold.

## Costs and decision rule

Charge two ticks adversely per fill plus USD 0.61 per side, USD 3.22 per
round trip. Re-run the entire rule with one additional adverse tick per
side, USD 4.22 per round trip. Loss controls can change which trades execute.
Staying flat earns zero. The report uses cents, including daily interval
endpoints. The base `gross` field includes price friction and excludes fees.
`reference_gross` removes both costs from the same base trades. Drawdown
tracks closed trades and can understate intratrade losses.

Use mean net P&L per eligible date after warmup, including every zero day.
Generate 5,000 bootstrap histories with seed 37517 by sampling contiguous
10-session blocks uniformly with replacement, wrapping at the end. Truncate
each history to the original session count. Use the 2.5th and 97.5th
percentiles of the daily means. Blocks allow for short-term dependence.
They cannot capture every regime change. Report annual contributions,
activity, missing observations and delayed exits alongside performance.

Advance only if the lower endpoint of the base 95% interval and the stressed
mean are both strictly positive. Any advance permits further paper testing
only. These trade bars cannot establish actual spreads, available liquidity,
fills at the first print, or performance at a seconds-long horizon.
