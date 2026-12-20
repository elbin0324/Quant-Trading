# V25 · What was known before the final half hour?

The [closing-pressure test](m25-plan.md) asks whether the direction since the prior cash close carries into the final half hour. The ES observations are timestamped proxies for those reference prices. The study has no observations of investors' hedging needs, the official auction price, or the expiration of the recorded futures contract.

[Detector](../quant/m25_events.py) · [Decision rows and risk grid](../artifacts/model25/events.csv.gz) · [Coverage](../artifacts/model25/coverage.json) · [Synthetic checks](../tests/test_m25_events.py)

## The two references

1. For each full evaluation date, find the immediately preceding actual NYSE session, including shortened sessions in the search. Require both dates to qualify under the same full-day exchange calendars as V21. A missing, shortened or excluded prior session prevents the decision. Never substitute a more distant close. The quarterly roll filter applies to both dates. Excluding the roll window reduces contract ambiguity but cannot establish the same expiration.
2. Use the last ES observation strictly before the prior session's 16:00 Eastern close. Its timestamp must be in 15:59:54–15:59:59. The [entry quality checks](m5-quality.md) must pass at that timestamp. An observation exactly at or after 16:00 cannot supply the reference.
3. On the current date use the first ES observation at or after 15:29:40, by 15:29:49, and apply the same quality screen. Check continuity from the opening reference through this instant. Reject any gap over ten seconds, jump over 0.5% or 180-second freeze in that interval. Do not require an intact overnight tape or a later exit price.
4. The main side `d` is the sign of the current mark minus the previous reference. The alternative `open_side` uses the opening grid mark on the same date. A tie means no order on that rule. Retain the row for other policies, including the long-only comparison.

A normal scheduled exit is 1,800 seconds from the decision. With at most ten seconds of observation delay it remains before 16:00. A discontinuity can delay a recovery. No part of the last half-hour return enters the side or risk calculations. The source timestamps assume Eastern local time, and the date identifies the session ending that day.

## Planning the stop

Use the last available ES observation at or before each five-minute boundary from 09:30 through 15:25, with at most nine seconds of delay back to the observation. The opening reference can therefore be just before the regular session. Record all 72 timestamps as `grid_s_00` through `grid_s_71` and their integer quarter-point prices as `grid_tick_00` through `grid_tick_71`. Time fields use seconds from 18:00 the previous calendar date. All prices are in ticks.

Let Q be the sum of the 71 squared changes in those tick prices. The elapsed grid covers 355 minutes. A simple estimate of the standard deviation of a thirty-minute price change is σ = √(30 Q / 355) ticks. The planned stop R is 1.5σ rounded up to a whole tick, with a minimum of twelve ticks. The estimate assumes variance scales with time. The final half hour can behave differently, and a delayed stop cannot guarantee the planned loss.

For example, 71 changes of ten ticks each give Q = 7,100, σ ≈ 24.49 ticks and R = 37 ticks. At $1.25 per tick plus $3.72 round-trip friction, one MES requires $49.97 of planned risk. The $120 cap could admit two contracts and the $240 cap up to three when the other funding checks pass.

## Availability

| First reason or retained decision | 2020 seed | 2021 through December 11, 2026 |
|---|---:|---:|
| Scheduled full dates | 235 | 1,482 |
| Current date in roll window | 20 | 116 |
| Missing current tape outside roll | 15 | 26 |
| Predecessor outside full calendar | 2 | 11 |
| Predecessor in roll window | 4 | 22 |
| Missing preceding tape | 4 | 5 |
| Preceding close missing or too old | 0 | 1 |
| Prior quality screen failed | 17 | 6 |
| No decision within nine seconds | 0 | 2 |
| Current quality screen failed | 8 | 4 |
| Missing or late grid observation | 3 | 9 |
| Interrupted grid history | 8 | 16 |
| **Eligible decision clocks** | **154** | **1,264** |

Among the 1,264 evaluation dates, 1,190 had an aligned external minute comparison at both reference and decision. At least one endpoint lacked that archive on the remaining 74. The opening reference was exactly 09:30 on 422 dates. Four main signals and six opening-reference signals had zero direction. The references called for opposite sides on 263 dates. R ranged from 12 to 570 ticks with a median of 53. The ordinary one-unit $120 cap could cover 1,127 of these risk distances before checking direction or cash. The upper end illustrates how volatility can eliminate a potential trade even when its direction is known.

The public `verify` routine checks the immediately preceding session, timestamps and ages of the grid, signs, Q, σ and R. Inspecting whether an observation was truly the most recent or whether an interruption fell between grid samples requires the private [ES archive](m2-tape.md).

The private replay rebuilt all 1,418 eligible records from the raw tapes with the preceding session truncated at its reference and the current session at the decision. It removed unpublished minute bars on both dates. Every row matched exactly. An independent search of the raw timestamps also recovered each of the 102,096 grid observations and both endpoints. Run `python -m unittest tests.test_m25_events` for a holiday, an early close, the year boundary, tie handling, missing prior observations, timing, interruptions, publication lags and altered input evidence.
