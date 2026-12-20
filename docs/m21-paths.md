# V21 execution and management clocks

[The plan](m21-plan.md) specifies delayed market instructions on historical ES observations. [The simulator](../quant/m21_paths.py) computes alternative paths for one MES contract at each decision. The [entry and management models](m21-learn.md) and account replay choose among those alternatives. This exercise assumes a price proxy. It cannot establish that a broker accepted an order, that an executable MES quote existed, or that several contracts could fill together.

## From a decision to a fill

`paths(day, raw, events)` uses the first two columns of the session tape, observed seconds since 18:00 ET and ES marks in index points. Each event supplies the date, decision second `s`, signed approach `d`, observed `mark` and frozen stop distance `r`. Mark and distance use integer quarter-point ticks. A decision must coincide with an actual observation. Both market directions get the same two delay scenarios. The key is `date, s, side, delay`.

Entry is submitted at the decision. Its reference is the first available mark at or after `s + delay`. No intervening price change cancels a submitted order. Every triggered exit uses the same full delay as its entry. The clock for a scheduled exit is fixed at `s + 600`. An earlier trigger wins only if its instruction is due strictly before this deadline. A trigger that cannot beat the clock stays visible in the audit. No new barrier is evaluated at or beyond the deadline. If a due time falls between observations, a later observation may be used by several instructions. There is no interpolation.

All prices in the output are ticks. For a priced exit, gross cents equal `side × (exit − entry) × 125`. One round trip costs 372 cents at six seconds and 622 cents at twelve. Net cents deduct this charge once. Prices can move adversely through any stop between observations or in transit. A planned stop distance limits neither realized loss nor drawdown.

## Alternative instructions

Signed movement starts from the actual entry mark. One R means `r` ticks. Each leg begins protected at −1R. The simulator evaluates every continuous observation in chronological order.

| Leg | First favorable instruction | Subsequent protection |
| --- | --- | --- |
| `static` | Submit exit at +2R | Keep initial stop until a trigger or scheduled exit |
| `early` | Submit exit at +1R | Keep initial stop until a trigger or scheduled exit |
| `trail` | At actionable +1R, raise protection and extend the target to +3R | Floor is the highest signed movement observed since activation less `ceil(3r / 4)` ticks |

Each consideration of a runner occurs before submitting the current mark's profit instruction. A jump directly past +2R can therefore activate the runner. A jump through +3R activates it and triggers its sale immediately. An earlier stop always precludes switching. The trailing floor can only rise. The early sale and a separate runner's instructions can both be in flight. A leg's first submitted exit is binding regardless of subsequent movement.

For each prefix `static_`, `early_`, `trail_`, the fields `trigger_s`, `due_s`, `exit_s` distinguish barrier observation, order arrival and actual reference time. `floor` records the final applicable stop relative to entry in signed ticks. `exit`, `gross`, `net` report settlement. `reason` is `stop`, `target`, `trail`, `time`, `gap` or `unresolved`. A stop or target outcome describes the instruction, even if the delayed mark realizes a gain or loss in the opposite direction.

## What the manager can see

The first move of at least +1R before a stop sets `touch_s` if `touch_s + delay < s + 600`. The manager receives only the following path features in addition to the entry context and trade orientation. All eight, along with `touch_s`, are missing without such a state.

| Feature | Known at the touch |
| --- | --- |
| `m_elapsed` | Seconds since entry |
| `m_fill_lag` | Seconds from decision to actual entry |
| `m_fill_slip` | Signed movement from decision to entry in R, positive when chasing price |
| `m_gain` | Signed movement since entry in R, including overshoots |
| `m_adverse` | Magnitude of worst adverse movement since entry in R |
| `m_efficiency` | Signed movement since entry divided by the sum of absolute mark changes |
| `m_recent` | Signed movement in R since the latest mark at least 30 seconds earlier, bounded by entry |
| `m_count` | Number of observations from entry through the touch, inclusive |

A truncated tape can support a management decision even when a subsequent settlement is unavailable. Only priced pairs can supply a realized change in value for training.

## Interruption convention

The common session checks flag an interval longer than ten seconds, a price jump greater than 0.5% of the previous mark, or 180 seconds without an observed change. The first affected observation sets `gap_s`. A flat run can begin before the decision. A frozen price cannot settle an order until a change appears. The recovery check includes flat time accrued before the interruption if the price becomes stale while an emergency exit is in transit.

* If an interruption intervenes before entry, `entry_gap` is true. A committed order can receive the first usable observed reference at or after its arrival **strictly before** the scheduled exit. Issue emergency liquidation from that reference with the full delay, capped by the scheduled exit.
* For an open leg without a pending sale, issue emergency liquidation at the first observed breach with the same delay and deadline cap. A previously committed order retains its earlier due time. A leg already sold is unaffected.
* For each affected leg, set `gap` and use the first usable returning price at or after the binding due time within that session segment. The result is conditional on this proxy and can favor or harm the position. The funded account halts further entries that day.
* Without a usable entry before the deadline, or without an observable exit before the segment ends, leave the missing references and all affected cash values unknown. A truncated tape without any returning observation may have no `gap_s`. Never fabricate a flat round trip. An unpriced commitment prevents aggregate account claims.

Synthetic [execution tests](../tests/test_m21_paths.py) cover mirrored sides, full latency, independent legs, prefix invariance, missed nominal arrival marks, direct jumps, irreversible submissions, deadline ties, interruption recovery and unresolved orders.

## Thirty-minute comparison in V22

The same engine accepts `paths(day, raw, events, horizon=1800)`. Its scheduled exit and the manager's action cutoff use `s + 1800` throughout. The session must have a full 30 minutes plus 45 seconds of runway before the next scheduled pause or close. Earlier triggers, observation quality, order delays, cash units and stop distances are unchanged. V21 uses the default `horizon=600`. The longer `horizon=7200` is available only at [V26's overnight clock](m26-paths.md).
